# Prepare le lancement EC2 P2 de Jaay a Londres et, uniquement sur
# confirmation explicite, lance une instance t3.micro Amazon Linux 2023.
# Par defaut, et avec -WhatIf, ce script n'effectue qu'une simulation :
# verification des ressources en lecture et affichage des parametres.
# Compatible Windows PowerShell 5.1. Fichier volontairement en ASCII seul.

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$Region = 'eu-west-2',
    [string]$InstanceType = 't3.micro',
    [string]$SubnetId = 'subnet-0d34c2ea288411a45',
    [string]$SecurityGroupName = 'jaay-web-http',
    [string]$InstanceProfileName = 'JaayEC2SSMRole',
    [int]$VolumeSizeGiB = 8,
    [switch]$Launch,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$expectedAccountId = '535961305607'
$maxUserDataBytes = 16384

$repoRoot = Split-Path -Parent $PSScriptRoot
$deployerPath = Join-Path $PSScriptRoot 'deployer-jaay.ps1'
$userDataPath = Join-Path $repoRoot 'build\jaay-user-data.sh'

function Invoke-AwsJson {
    param([Parameter(Mandatory = $true)][string[]]$ArgumentList)

    $rawOutput = & aws @ArgumentList --output json
    if ($LASTEXITCODE -ne 0) {
        throw "La commande AWS a echoue: aws $($ArgumentList -join ' ')"
    }
    if ([string]::IsNullOrWhiteSpace([string]$rawOutput)) {
        throw "La commande AWS n'a retourne aucun resultat: aws $($ArgumentList -join ' ')"
    }
    $jsonText = ($rawOutput -join "`n")
    return ($jsonText | ConvertFrom-Json)
}

function Get-ItemCount {
    param($Value)

    if ($null -eq $Value) {
        return 0
    }
    return @($Value).Count
}

function Assert-Condition {
    param(
        [Parameter(Mandatory = $true)][bool]$Condition,
        [Parameter(Mandatory = $true)][string]$Message
    )

    if (-not $Condition) {
        throw $Message
    }
}

if (!(Test-Path -LiteralPath $deployerPath -PathType Leaf)) {
    throw "Generateur de User Data introuvable: $deployerPath"
}

# Reutilise le generateur existant : verification des sources, archive,
# injection dans le modele et controle de la limite User Data.
& $deployerPath -RepoRoot $repoRoot -OutputPath $userDataPath

if (!(Test-Path -LiteralPath $userDataPath -PathType Leaf)) {
    throw "User Data introuvable apres generation: $userDataPath"
}
$userDataInfo = Get-Item -LiteralPath $userDataPath
if ($userDataInfo.Length -gt $maxUserDataBytes) {
    throw "User Data trop volumineux: $($userDataInfo.Length) octets (maximum $maxUserDataBytes)"
}
$firstLine = Get-Content -LiteralPath $userDataPath -TotalCount 1
Assert-Condition -Condition ($firstLine -eq '#!/bin/bash') -Message 'La premiere ligne du User Data doit etre #!/bin/bash'
$userDataHash = (Get-FileHash -LiteralPath $userDataPath -Algorithm SHA256).Hash.ToLowerInvariant()

# Identite : seul le compte Jaay et l'utilisateur operateur jaay-papa sont acceptes.
$identity = Invoke-AwsJson -ArgumentList @('sts', 'get-caller-identity')
Assert-Condition -Condition ($identity.Account -eq $expectedAccountId) -Message "Compte AWS inattendu: $($identity.Account)"
Assert-Condition -Condition ($identity.Arn -like '*:user/jaay-papa') -Message "Identite inattendue pour le lancement, attendu l'utilisateur jaay-papa: $($identity.Arn)"

# Sous-reseau exact retenu pour P2.
$subnetResult = Invoke-AwsJson -ArgumentList @('ec2', 'describe-subnets', '--region', $Region, '--subnet-ids', $SubnetId)
$subnets = @($subnetResult.Subnets)
Assert-Condition -Condition ($subnets.Count -eq 1) -Message "Sous-reseau introuvable ou ambigu: $SubnetId"
$subnet = $subnets[0]
Assert-Condition -Condition ($subnet.State -eq 'available') -Message "Le sous-reseau $SubnetId n'est pas available: $($subnet.State)"
Assert-Condition -Condition ($subnet.MapPublicIpOnLaunch -eq $true) -Message "Le sous-reseau $SubnetId n'attribue pas d'IP publique au lancement"

# Groupe de securite Jaay de Londres, dans le meme VPC que le sous-reseau.
$sgResult = Invoke-AwsJson -ArgumentList @(
    'ec2', 'describe-security-groups', '--region', $Region,
    '--filters', "Name=group-name,Values=$SecurityGroupName", 'Name=tag:Projet,Values=jaay'
)
$securityGroups = @($sgResult.SecurityGroups)
Assert-Condition -Condition ($securityGroups.Count -eq 1) -Message "Groupe de securite $SecurityGroupName tague Projet=jaay introuvable ou ambigu"
$securityGroup = $securityGroups[0]
Assert-Condition -Condition ($securityGroup.VpcId -eq $subnet.VpcId) -Message 'Le groupe de securite et le sous-reseau ne sont pas dans le meme VPC'

$ingressRules = @($securityGroup.IpPermissions)
Assert-Condition -Condition ($ingressRules.Count -ge 1) -Message 'Aucune regle entrante trouvee sur le groupe de securite'
foreach ($rule in $ingressRules) {
    $isTcp80 = (($rule.IpProtocol -eq 'tcp') -or ($rule.IpProtocol -eq '6')) -and ([int]$rule.FromPort -eq 80) -and ([int]$rule.ToPort -eq 80)
    $ranges = @($rule.IpRanges)
    $exactHttpRule = $isTcp80 -and ($ranges.Count -eq 1) -and ($ranges[0].CidrIp -eq '0.0.0.0/0') -and ((Get-ItemCount $rule.Ipv6Ranges) -eq 0) -and ((Get-ItemCount $rule.UserIdGroups) -eq 0) -and ((Get-ItemCount $rule.PrefixListIds) -eq 0)
    Assert-Condition -Condition $exactHttpRule -Message "Regle entrante non conforme au besoin P2 (TCP 80 uniquement): $($rule | ConvertTo-Json -Compress)"
}

# AMI Amazon Linux 2023 x86_64 recente, hors variantes minimal.
$amiResult = Invoke-AwsJson -ArgumentList @(
    'ec2', 'describe-images', '--region', $Region,
    '--owners', 'amazon',
    '--filters',
    'Name=name,Values=al2023-ami-2023.*-x86_64',
    'Name=architecture,Values=x86_64',
    'Name=root-device-type,Values=ebs',
    'Name=virtualization-type,Values=hvm',
    'Name=state,Values=available'
)
$amiCandidates = @($amiResult.Images | Where-Object { $_.Name -notlike '*minimal*' } | Sort-Object -Property CreationDate -Descending)
Assert-Condition -Condition ($amiCandidates.Count -ge 1) -Message 'Aucune AMI Amazon Linux 2023 x86_64 disponible trouvee'
$ami = $amiCandidates[0]
Assert-Condition -Condition ($ami.Architecture -eq 'x86_64') -Message "Architecture AMI inattendue: $($ami.Architecture)"
Assert-Condition -Condition ($ami.RootDeviceType -eq 'ebs') -Message "Type de peripherique racine AMI inattendu: $($ami.RootDeviceType)"
Assert-Condition -Condition (-not [string]::IsNullOrWhiteSpace([string]$ami.RootDeviceName)) -Message 'Nom de peripherique racine AMI absent'

$blockDeviceMappings = "DeviceName={0},Ebs={{VolumeSize={1},VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}}" -f $ami.RootDeviceName, $VolumeSizeGiB

Write-Output '--- Parametres du lancement P2 ---'
Write-Output "Compte: $expectedAccountId"
Write-Output "Appelant: $($identity.Arn)"
Write-Output "Region: $Region"
Write-Output "Type d'instance: $InstanceType"
Write-Output "AMI: $($ami.ImageId) ($($ami.Name), creee le $($ami.CreationDate))"
Write-Output "Sous-reseau: $SubnetId (AZ $($subnet.AvailabilityZone), VPC $($subnet.VpcId))"
Write-Output "Groupe de securite: $($securityGroup.GroupId) ($SecurityGroupName)"
Write-Output "Instance profile: $InstanceProfileName (transmis par nom, sans cle SSH)"
Write-Output "User Data: $userDataPath ($($userDataInfo.Length) octets, sha256=$userDataHash)"
Write-Output "Volume racine: $($ami.RootDeviceName), ${VolumeSizeGiB} Gio gp3 chiffre, suppression avec l'instance"
Write-Output 'Tags: Projet=jaay sur instance et volume ; Name=jaay-p2 sur instance'
Write-Output 'IMDS: IMDSv2 obligatoire, hop limit 1'
Write-Output 'Quantite: 1'

# Une seule occurrence de l'option de specifications de tags, suivie
# des specifications instance puis volume dans l'appel unique ci-dessous.
$runArguments = @(
    'ec2', 'run-instances',
    '--region', $Region,
    '--image-id', $ami.ImageId,
    '--instance-type', $InstanceType,
    '--subnet-id', $SubnetId,
    '--security-group-ids', $securityGroup.GroupId,
    '--iam-instance-profile', "Name=$InstanceProfileName",
    '--user-data', "file://$userDataPath",
    '--metadata-options', 'HttpTokens=required,HttpPutResponseHopLimit=1',
    '--block-device-mappings', $blockDeviceMappings,
    '--tag-specifications',
    'ResourceType=instance,Tags=[{Key=Projet,Value=jaay},{Key=Name,Value=jaay-p2}]',
    'ResourceType=volume,Tags=[{Key=Projet,Value=jaay}]',
    '--count', '1'
)

if ($WhatIfPreference) {
    Write-Output 'MODE SIMULATION (--WhatIf): aucune instance creee. Relancer avec -Launch pour demander le lancement.'
    return
}

if ($DryRun) {
    $dryRunArguments = @($runArguments) + '--dry-run'
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $dryRunRaw = & aws @dryRunArguments --output json 2>&1
    $dryRunExitCode = $LASTEXITCODE
    $ErrorActionPreference = $previousPreference
    $dryRunText = ($dryRunRaw -join "`n")
    if (($dryRunExitCode -ne 0) -and ($dryRunText -match 'DryRunOperation')) {
        Write-Output 'DRYRUN_VALIDATION_OK: DryRunOperation recu, autorisations suffisantes et aucune instance creee.'
        return
    }
    throw "Echec du DryRun de lancement: $dryRunText"
}

if (-not $Launch) {
    Write-Output 'MODE SIMULATION: aucune instance creee. Relancer avec -Launch pour demander le lancement, ou -DryRun pour tester les autorisations sans creer d instance.'
    return
}

$choiceDescriptions = @(
    [System.Management.Automation.Host.ChoiceDescription]::new('&Oui, lancer une instance'),
    [System.Management.Automation.Host.ChoiceDescription]::new('&Non, annuler')
)
$decision = $Host.UI.PromptForChoice(
    'Lancement EC2 P2',
    'Creer une instance avec les parametres affiches ci-dessus ?',
    $choiceDescriptions,
    1
)
if ($decision -ne 0) {
    throw 'Lancement annule par l operateur'
}

$launchRaw = & aws @runArguments --output json
if ($LASTEXITCODE -ne 0) {
    throw 'La commande de lancement EC2 a echoue'
}
$launchResult = (($launchRaw -join "`n") | ConvertFrom-Json)
$launchedInstances = @($launchResult.Instances)
Assert-Condition -Condition ($launchedInstances.Count -eq 1) -Message 'La reponse de lancement ne contient pas exactement une instance'
Write-Output "INSTANCE_ID=$($launchedInstances[0].InstanceId)"
Write-Output "PUBLIC_IP=$($launchedInstances[0].PublicIpAddress)"
