[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Quiet10', 'Continuous', 'Success', 'Failure', 'Compression')]
    [string]$Mode
)

switch ($Mode) {
    'Quiet10' {
        Start-Sleep -Seconds 10
        exit 0
    }
    'Continuous' {
        1..30 | ForEach-Object {
            Write-Output "mock output $_"
            Start-Sleep -Milliseconds 150
        }
        exit 0
    }
    'Success' {
        Write-Output 'mock command completed'
        exit 0
    }
    'Failure' {
        [Console]::Error.WriteLine('mock command failed')
        exit 27
    }
    'Compression' {
        Write-Output 'Compressing verified mock image...'
        Start-Sleep -Seconds 3
        Write-Output 'Compression complete.'
        exit 0
    }
}
