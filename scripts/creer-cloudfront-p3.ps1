$ErrorActionPreference = 'Stop'

$ExpectedAccountId = '535961305607'
$Region = 'eu-west-2'
$BucketName = 'jaay-catalogue-535961305607-eu-west-2-535961305607-eu-west-2-an'
$BucketDomain = "$BucketName.s3.$Region.amazonaws.com"
$OacName = 'jaay-catalogue-oac'
$CallerReference = 'jaay-p3-catalogue-001'
$Comment = 'Jaay P3 catalogue'
$OriginId = 'jaay-s3-origin'

$RepoRoot = (Get-Location).Path
$BuildDir = Join-Path $RepoRoot 'build'
$StatePath = Join-Path $BuildDir 'cloudfront-p3-state.json'
$ConfigPath = Join-Path $BuildDir 'cloudfront-p3-distribution-config.json'
$ConfigUri = 'file://build/cloudfront-p3-distribution-config.json'

if (!(Test-Path -LiteralPath (Join-Path $RepoRoot 'web\index.html'))) {
    throw 'Executer cette procedure depuis la racine du depot Jaay.'
}
if (!(Test-Path -LiteralPath $BuildDir -PathType Container)) {
    New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
}

function Invoke-AwsJson {
    param([Parameter(Mandatory = $true)][string[]]$ArgumentList)
    $raw = & aws @ArgumentList --output json
    if ($LASTEXITCODE -ne 0) { throw "La commande AWS a echoue: aws $($ArgumentList -join ' ')" }
    return ((($raw -join "`n")) | ConvertFrom-Json)
}

function Invoke-AwsRaw {
    param([Parameter(Mandatory = $true)][string[]]$ArgumentList)
    $raw = & aws @ArgumentList --output json
    $code = $LASTEXITCODE
    return [PSCustomObject]@{ ExitCode = $code; Text = ($raw -join "`n") }
}

function Assert-Condition {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Save-State {
    param([string]$OacIdValue, [string]$DistributionIdValue, [string]$DistributionArnValue, [string]$DomainNameValue, [string]$StatusValue)
    $state = [ordered]@{
        OacId = $OacIdValue
        DistributionId = $DistributionIdValue
        DistributionArn = $DistributionArnValue
        DomainName = $DomainNameValue
        Status = $StatusValue
    }
    $state | ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding ASCII
}

function Get-DistributionVerified {
    param([string]$DistributionIdValue, [string]$ExpectedOacId)

    Assert-Condition (-not [string]::IsNullOrWhiteSpace($ExpectedOacId)) 'Un identifiant d OAC attendu est requis pour verifier une distribution.'

    $result = Invoke-AwsJson -ArgumentList @('cloudfront', 'get-distribution', '--id', $DistributionIdValue)
    $distribution = $result.Distribution
    $config = $distribution.DistributionConfig
    $origins = @($config.Origins.Items)
    Assert-Condition ($origins.Count -eq 1) 'La distribution doit avoir exactement une origine.'
    $origin = $origins[0]

    $originOacId = $origin.OriginAccessControlId
    if ([string]::IsNullOrWhiteSpace([string]$originOacId) -and $origin.S3OriginConfig) {
        $originOacId = $origin.S3OriginConfig.OriginAccessControlId
    }
    Assert-Condition (-not [string]::IsNullOrWhiteSpace([string]$originOacId)) 'OriginAccessControlId absent de l origine verifiee.'
    Assert-Condition ($originOacId -eq $ExpectedOacId) "OriginAccessControlId inattendu: $originOacId"

    Assert-Condition ($origin.DomainName -eq $BucketDomain) "Domaine d'origine inattendu: $($origin.DomainName)"
    Assert-Condition ($config.DefaultRootObject -eq 'index.html') "DefaultRootObject inattendu: $($config.DefaultRootObject)"
    Assert-Condition ($config.DefaultCacheBehavior.TargetOriginId -eq $origin.Id) 'TargetOriginId incoherent avec l origine.'
    Assert-Condition ($config.DefaultCacheBehavior.ViewerProtocolPolicy -eq 'redirect-to-https') 'ViewerProtocolPolicy doit etre redirect-to-https.'
    Assert-Condition ($config.ViewerCertificate.CloudFrontDefaultCertificate -eq $true) 'ViewerCertificate.CloudFrontDefaultCertificate doit etre true.'
    Assert-Condition ($config.Enabled -eq $true) 'La distribution doit etre activee.'
    return $distribution
}

function Find-JaayDistribution {
    param([string]$ExpectedOacId)

    $list = Invoke-AwsJson -ArgumentList @('cloudfront', 'list-distributions')
    $items = @()
    if ($list.DistributionList -and $list.DistributionList.Items) { $items = @($list.DistributionList.Items) }
    $candidates = @($items | Where-Object {
        $_.Comment -eq $Comment -and @($_.Origins.Items | Where-Object { $_.DomainName -eq $BucketDomain }).Count -ge 1
    })
    if ($candidates.Count -gt 1) { throw 'Plusieurs distributions correspondent a Jaay P3, arret manuel requis.' }
    if ($candidates.Count -eq 0) { return $null }
    return (Get-DistributionVerified -DistributionIdValue $candidates[0].Id -ExpectedOacId $ExpectedOacId)
}

# Identite : seul le compte Jaay et l'utilisateur jaay-papa sont acceptes.
$identity = Invoke-AwsJson -ArgumentList @('sts', 'get-caller-identity')
Assert-Condition ($identity.Account -eq $ExpectedAccountId) "Compte AWS inattendu: $($identity.Account)"
Assert-Condition ($identity.Arn -like '*:user/jaay-papa') "Identite inattendue, attendu jaay-papa: $($identity.Arn)"
Write-Output "Appelant: $($identity.Arn)"

# Etat local reprenable.
$oacId = $null
$distributionId = $null
if (Test-Path -LiteralPath $StatePath -PathType Leaf) {
    $saved = (Get-Content -LiteralPath $StatePath -Raw) | ConvertFrom-Json
    if ($saved.OacId) { $oacId = $saved.OacId }
    if ($saved.DistributionId) { $distributionId = $saved.DistributionId }
}

# Resolution de l'OAC avant toute validation de distribution.
if ($oacId) {
    $oacResult = Invoke-AwsJson -ArgumentList @('cloudfront', 'get-origin-access-control', '--id', $oacId)
    $oac = $oacResult.OriginAccessControl
    Assert-Condition ($null -ne $oac.OriginAccessControlConfig) 'OriginAccessControlConfig absent de la reponse GetOriginAccessControl.'
    Assert-Condition ($oac.OriginAccessControlConfig.Name -eq $OacName) "Nom d'OAC inattendu: $($oac.OriginAccessControlConfig.Name)"
    Assert-Condition ($oac.OriginAccessControlConfig.SigningProtocol -eq 'sigv4') "SigningProtocol inattendu: $($oac.OriginAccessControlConfig.SigningProtocol)"
    Assert-Condition ($oac.OriginAccessControlConfig.SigningBehavior -eq 'always') "SigningBehavior inattendu: $($oac.OriginAccessControlConfig.SigningBehavior)"
    Assert-Condition ($oac.OriginAccessControlConfig.OriginAccessControlOriginType -eq 's3') "Type d'origine OAC inattendu: $($oac.OriginAccessControlConfig.OriginAccessControlOriginType)"
    Write-Output "OAC existant verifie: $oacId"
} else {
    $oacRaw = Invoke-AwsRaw -ArgumentList @(
        'cloudfront', 'create-origin-access-control',
        '--origin-access-control-config',
        "Name=$OacName,Description=Jaay-P3-S3-OAC,SigningProtocol=sigv4,SigningBehavior=always,OriginAccessControlOriginType=s3"
    )
    if ($oacRaw.ExitCode -ne 0) {
        if ($oacRaw.Text -match 'OriginAccessControlAlreadyExists') {
            throw 'OAC deja existant sans ID local exploitable: liste des OAC non autorisee par Jaay-CloudFront-P3, recuperation manuelle de l ID requise.'
        }
        throw "Creation de l'OAC echouee: $($oacRaw.Text)"
    }
    $oacResult = ($oacRaw.Text | ConvertFrom-Json)
    $oacId = $oacResult.OriginAccessControl.Id
    Assert-Condition (-not [string]::IsNullOrWhiteSpace([string]$oacId)) "ID d'OAC absent de la reponse de creation."
    Save-State -OacIdValue $oacId -DistributionIdValue $distributionId -DistributionArnValue $null -DomainNameValue $null -StatusValue $null
    Write-Output "OAC cree: $oacId"
}

# Distribution deja connue par l'etat local : verification stricte seulement, aucune creation.
if ($distributionId) {
    $distribution = Get-DistributionVerified -DistributionIdValue $distributionId -ExpectedOacId $oacId
    Save-State -OacIdValue $oacId -DistributionIdValue $distribution.Id -DistributionArnValue $distribution.ARN -DomainNameValue $distribution.DomainName -StatusValue $distribution.Status
    Write-Output "Distribution existante verifiee: $($distribution.Id) $($distribution.DomainName) statut=$($distribution.Status)"
    return
}

# Distribution existante decouverte par la liste : adoption seulement si exactement une et conforme, OAC compris.
$existing = Find-JaayDistribution -ExpectedOacId $oacId
if ($existing) {
    Save-State -OacIdValue $oacId -DistributionIdValue $existing.Id -DistributionArnValue $existing.ARN -DomainNameValue $existing.DomainName -StatusValue $existing.Status
    Write-Output "Distribution existante adoptee et verifiee: $($existing.Id) $($existing.DomainName) statut=$($existing.Status)"
    return
}

# Configuration complete de distribution, ecrite dans build/ ignore.
$config = [ordered]@{
    CallerReference = $CallerReference
    Comment = $Comment
    Enabled = $true
    DefaultRootObject = 'index.html'
    Origins = [ordered]@{
        Quantity = 1
        Items = @([ordered]@{
            Id = $OriginId
            DomainName = $BucketDomain
            OriginPath = ''
            S3OriginConfig = [ordered]@{
                OriginAccessIdentity = ''
            }
            OriginAccessControlId = $oacId
        })
    }
    DefaultCacheBehavior = [ordered]@{
        TargetOriginId = $OriginId
        ViewerProtocolPolicy = 'redirect-to-https'
        AllowedMethods = [ordered]@{ Quantity = 2; Items = @('GET', 'HEAD'); CachedMethods = [ordered]@{ Quantity = 2; Items = @('GET', 'HEAD') } }
        Compress = $true
        MinTTL = 0
        DefaultTTL = 86400
        MaxTTL = 31536000
        ForwardedValues = [ordered]@{
            QueryString = $false
            Cookies = [ordered]@{ Forward = 'none' }
            Headers = [ordered]@{ Quantity = 0 }
            QueryStringCacheKeys = [ordered]@{ Quantity = 0 }
        }
    }
    CacheBehaviors = [ordered]@{ Quantity = 0 }
    CustomErrorResponses = [ordered]@{ Quantity = 0 }
    ViewerCertificate = [ordered]@{
        CloudFrontDefaultCertificate = $true
    }
    Restrictions = [ordered]@{ GeoRestriction = [ordered]@{ RestrictionType = 'none'; Quantity = 0 } }
    Logging = [ordered]@{ Enabled = $false; IncludeCookies = $false; Bucket = ''; Prefix = '' }
    PriceClass = 'PriceClass_100'
    HttpVersion = 'http2'
    IsIPV6Enabled = $true
}
$config | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $ConfigPath -Encoding ASCII

$createRaw = Invoke-AwsRaw -ArgumentList @(
    'cloudfront', 'create-distribution',
    '--distribution-config', $ConfigUri
)

if ($createRaw.ExitCode -ne 0) {
    if ($createRaw.Text -match 'DistributionAlreadyExists') {
        $existing = Find-JaayDistribution -ExpectedOacId $oacId
        if ($existing) {
            Save-State -OacIdValue $oacId -DistributionIdValue $existing.Id -DistributionArnValue $existing.ARN -DomainNameValue $existing.DomainName -StatusValue $existing.Status
            Write-Output "Distribution deja existante adoptee et verifiee: $($existing.Id) $($existing.DomainName) statut=$($existing.Status)"
            return
        }
    }
    throw "Creation de la distribution echouee: $($createRaw.Text)"
}

$created = ($createRaw.Text | ConvertFrom-Json)
$distributionId = $created.Distribution.Id
Save-State -OacIdValue $oacId -DistributionIdValue $distributionId -DistributionArnValue $created.Distribution.ARN -DomainNameValue $created.Distribution.DomainName -StatusValue $created.Distribution.Status

$distribution = Get-DistributionVerified -DistributionIdValue $distributionId -ExpectedOacId $oacId
Save-State -OacIdValue $oacId -DistributionIdValue $distribution.Id -DistributionArnValue $distribution.ARN -DomainNameValue $distribution.DomainName -StatusValue $distribution.Status

Write-Output "DISTRIBUTION_ID=$($distribution.Id)"
Write-Output "DISTRIBUTION_ARN=$($distribution.ARN)"
Write-Output "DOMAIN_NAME=$($distribution.DomainName)"
Write-Output "STATUS=$($distribution.Status)"
Write-Output "Etat local enregistre dans: $StatePath"
