$config = Get-Content ".\cloudfront-config.json" -Raw | ConvertFrom-Json

$s3 = [PSCustomObject]@{
    Id = "falcon-s3-origin"
    DomainName = "falcon-ai-frontend-production-837270737259.s3.us-east-1.amazonaws.com"
    OriginPath = ""
    CustomHeaders = [PSCustomObject]@{ Quantity = 0 }
    S3OriginConfig = [PSCustomObject]@{ OriginAccessIdentity = "" }
}

$alb = [PSCustomObject]@{
    Id = "falcon-alb-origin"
    DomainName = "falcon-alb-1788400092.us-east-1.elb.amazonaws.com"
    OriginPath = ""
    CustomHeaders = [PSCustomObject]@{ Quantity = 0 }
    CustomOriginConfig = [PSCustomObject]@{
        HTTPPort = 80
        HTTPSPort = 443
        OriginProtocolPolicy = "http-only"
        OriginSslProtocols = [PSCustomObject]@{
            Quantity = 1
            Items = @("TLSv1.2")
        }
        OriginReadTimeout = 60
        OriginKeepaliveTimeout = 5
    }
}

$api = [PSCustomObject]@{
    PathPattern = "/api/*"
    TargetOriginId = "falcon-alb-origin"
    TrustedSigners = [PSCustomObject]@{ Enabled = $false; Quantity = 0 }
    TrustedKeyGroups = [PSCustomObject]@{ Enabled = $false; Quantity = 0 }
    ViewerProtocolPolicy = "redirect-to-https"
    AllowedMethods = [PSCustomObject]@{
        Quantity = 7
        Items = @("HEAD","DELETE","POST","GET","OPTIONS","PUT","PATCH")
        CachedMethods = [PSCustomObject]@{
            Quantity = 2
            Items = @("HEAD","GET")
        }
    }
    SmoothStreaming = $false
    Compress = $true
    LambdaFunctionAssociations = [PSCustomObject]@{ Quantity = 0 }
    FunctionAssociations = [PSCustomObject]@{ Quantity = 0 }
    FieldLevelEncryptionId = ""
    CachePolicyId = "4135ea2d-6df8-44a3-9df3-4b5a84eac0d6"
    OriginRequestPolicyId = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
}

$config.DistributionConfig.Origins = [PSCustomObject]@{
    Quantity = 2
    Items = @($s3,$alb)
}

$config.DistributionConfig.DefaultCacheBehavior.TargetOriginId = "falcon-s3-origin"

$config.DistributionConfig.CacheBehaviors = [PSCustomObject]@{
    Quantity = 1
    Items = @($api)
}

$config.DistributionConfig |
    ConvertTo-Json -Depth 30 |
    Set-Content ".\cloudfront-update.json"

Write-Host "DONE - cloudfront-update.json created"