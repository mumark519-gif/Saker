$config = Get-Content ".\cloudfront-current.json" -Raw | ConvertFrom-Json

$behavior = $config.DistributionConfig.CacheBehaviors.Items |
    Where-Object { $_.PathPattern -eq "/api/*" }

$behavior.FunctionAssociations = [PSCustomObject]@{
    Quantity = 1
    Items = @(
        [PSCustomObject]@{
            FunctionARN = "arn:aws:cloudfront::837270737259:function/falcon-api-rewrite"
            EventType = "viewer-request"
        }
    )
}

$config.DistributionConfig |
    ConvertTo-Json -Depth 30 |
    Set-Content ".\cloudfront-function-update.json"

Write-Host "DONE - function attached to /api/*"