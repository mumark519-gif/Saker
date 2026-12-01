$config = Get-Content ".\cloudfront-config.json" -Raw | ConvertFrom-Json

$albOrigin = [PSCustomObject]@{
    Id = "falcon-alb-origin"
    DomainName = "falcon-alb-1788400092.us-east-1.elb.amazonaws.com"
    OriginPath = ""
    CustomHeaders = [PSCustomObject]@{
        Quantity = 0
    }
    CustomOriginConfig = [PSCustomObject]@{
        HTTPPort = 80
        HTTPSPort = 443
        OriginProtocolPolicy = "http-only"
        OriginSslProtocols = [PSCustomObject]@{
            Quantity = 1
            Items = @("TLSv1.2")
        }
        OriginReadTimeout = 30
        OriginKeepaliveTimeout = 5
    }
}

$config.DistributionConfig.Origins.Items += $albOrigin
$config.DistributionConfig.Origins.Quantity = $config.DistributionConfig.Origins.Items.Count

$config.DistributionConfig |
    ConvertTo-Json -Depth 30 |
    Set-Content ".\cloudfront-update.json"

Write-Host "ALB origin added."