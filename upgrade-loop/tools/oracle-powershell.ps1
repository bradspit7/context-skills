# oracle-powershell.ps1 -- the PowerShell parse oracle for guard-replay --rewrite-check.
#
# PowerShell's own parser ([System.Management.Automation.Language.Parser]::ParseInput) is the
# independent oracle the session-trailer card is checked against for PowerShell tool calls
# (commit responsibility record, design revision 4, Acceptance). It imports nothing from
# this repository. Pure ASCII: Windows PowerShell 5.1 reads a BOM-less script as ANSI.
#
# Input  (-In):  JSON lines {"id": ..., "text": <command>, "nodes": <bool>}
# Output (-Out): JSON lines {"id": ..., "error": <bool>, "commands": [...], "nodes": [...]}
#   commands  one entry per CommandAst: {"el": [[start, end, value_b64, quoted], ...],
#             "ctx": [ancestor AST type names], "heredoc": false}. el[0] is the command name.
#             value_b64 is the element's literal value (base64 of its UTF-8 bytes), or null
#             when PowerShell decides it at run time (a variable, a subexpression).
#   nodes     every AST node: [type name, start, end, parent index].
# Offsets are .NET string offsets (UTF-16 code units); the caller converts them.
param([Parameter(Mandatory = $true)][string]$In, [Parameter(Mandatory = $true)][string]$Out)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding $false
$L = [System.Management.Automation.Language.Ast]

# Untyped on purpose: a [string] parameter turns $null into "", and an unknown value would
# then read as an empty literal instead of null.
function B64($s) {
    if ($null -eq $s) { return 'null' }
    return '"' + [Convert]::ToBase64String($utf8.GetBytes($s)) + '"'
}

function Element([System.Management.Automation.Language.Ast]$e) {
    $v = $null; $q = 'false'
    if ($e -is [System.Management.Automation.Language.StringConstantExpressionAst]) {
        $v = $e.Value
        if ($e.StringConstantType -ne 'BareWord') { $q = 'true' }
    } elseif ($e -is [System.Management.Automation.Language.CommandParameterAst]) {
        if ($null -eq $e.Argument) { $v = $e.Extent.Text }
    } elseif ($e -is [System.Management.Automation.Language.ExpandableStringExpressionAst]) {
        $q = 'true'
        if ($e.NestedExpressions.Count -eq 0) { $v = $e.Value }
    }
    return '[' + $e.Extent.StartOffset + ',' + $e.Extent.EndOffset + ',' + (B64 $v) + ',' + $q + ']'
}

# The node's own fields the re-parse must also preserve, beyond its type and range.
function Attr($n) {
    if ($n -is [System.Management.Automation.Language.CommandAst]) { return 'inv=' + $n.InvocationOperator }
    if ($n -is [System.Management.Automation.Language.StringConstantExpressionAst]) { return 'sc=' + $n.StringConstantType }
    if ($n -is [System.Management.Automation.Language.AssignmentStatementAst]) { return 'op=' + $n.Operator }
    if ($n -is [System.Management.Automation.Language.BinaryExpressionAst]) { return 'op=' + $n.Operator }
    if ($n -is [System.Management.Automation.Language.UnaryExpressionAst]) { return 'op=' + $n.TokenKind }
    if ($n -is [System.Management.Automation.Language.CommandParameterAst]) { return 'p=' + $n.ParameterName }
    if ($n -is [System.Management.Automation.Language.PipelineAst]) { return 'n=' + $n.PipelineElements.Count }
    return ''
}

$reader = New-Object System.IO.StreamReader($In, $utf8)
$writer = New-Object System.IO.StreamWriter($Out, $false, $utf8)
$writer.NewLine = "`n"
try {
    while ($null -ne ($line = $reader.ReadLine())) {
        if ($line.Trim().Length -eq 0) { continue }
        $req = $line | ConvertFrom-Json
        $tokens = $null; $errors = $null
        $ast = [System.Management.Automation.Language.Parser]::ParseInput([string]$req.text, [ref]$tokens, [ref]$errors)
        $all = $ast.FindAll({ param($a) $true }, $true)
        $index = New-Object 'System.Collections.Generic.Dictionary[object,int]'
        $index[$ast] = 0
        $i = 1
        foreach ($n in $all) { if (-not $index.ContainsKey($n)) { $index[$n] = $i; $i++ } }
        $cmds = New-Object System.Collections.Generic.List[string]
        foreach ($n in $all) {
            if (-not ($n -is [System.Management.Automation.Language.CommandAst])) { continue }
            $els = @()
            foreach ($e in $n.CommandElements) { $els += (Element $e) }
            $ctx = New-Object System.Collections.Generic.SortedSet[string]
            $p = $n.Parent
            while ($null -ne $p) { [void]$ctx.Add($p.GetType().Name); $p = $p.Parent }
            if ($n.InvocationOperator -ne 'Unknown') { [void]$ctx.Add('Invoke' + $n.InvocationOperator) }
            $ctxs = @(); foreach ($c in $ctx) { $ctxs += ('"' + $c + '"') }
            $cmds.Add('{"el":[' + ($els -join ',') + '],"ctx":[' + ($ctxs -join ',') + '],"heredoc":false}')
        }
        $err = 'false'
        if ($errors.Count -gt 0) { $err = 'true' }
        $sb = New-Object System.Text.StringBuilder
        [void]$sb.Append('{"id":' + ($req.id | ConvertTo-Json -Compress) + ',"error":' + $err)
        [void]$sb.Append(',"commands":[' + ($cmds -join ',') + ']')
        if ($req.nodes) {
            $rows = New-Object System.Collections.Generic.List[string]
            $rows.Add('["' + $ast.GetType().Name + '",' + $ast.Extent.StartOffset + ',' + $ast.Extent.EndOffset + ',-1,"' + (Attr $ast) + '"]')
            foreach ($n in $all) {
                if ([object]::ReferenceEquals($n, $ast)) { continue }
                $pi = -1
                if ($null -ne $n.Parent -and $index.ContainsKey($n.Parent)) { $pi = $index[$n.Parent] }
                $rows.Add('["' + $n.GetType().Name + '",' + $n.Extent.StartOffset + ',' + $n.Extent.EndOffset + ',' + $pi + ',"' + (Attr $n) + '"]')
            }
            [void]$sb.Append(',"nodes":[' + ($rows -join ',') + ']')
        }
        [void]$sb.Append('}')
        $writer.WriteLine($sb.ToString())
    }
} finally {
    $reader.Close()
    $writer.Close()
}
