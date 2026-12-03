<#
.SYNOPSIS
    End-to-end smoke test against the RUNNING services (start them with run-all.ps1).

.DESCRIPTION
    Unit and integration tests prove each service in isolation, with fakes for its
    neighbours. This script proves the real pieces work together over real HTTP:
    browser -> gateway -> service. Each later phase adds its own checks here.

    Exit code 0 = every check passed, 1 = at least one failed.

.EXAMPLE
    .\scripts\run-all.ps1 ; .\scripts\smoke-test.ps1
#>
[CmdletBinding()]
param(
    [string]$Gateway = 'http://127.0.0.1:8000'
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$script:failures = 0

function Invoke-Api {
    <#
    Call an endpoint and return status, parsed JSON body and headers WITHOUT throwing on
    4xx/5xx. (Windows PowerShell's Invoke-WebRequest throws for any non-2xx status.)
    #>
    param(
        [string]$Method,
        [string]$Path,
        [object]$Body,
        [hashtable]$Headers = @{},
        [string]$BaseUrl = $Gateway
    )
    $params = @{
        Uri             = "$BaseUrl$Path"
        Method          = $Method
        Headers         = $Headers
        UseBasicParsing = $true
        TimeoutSec      = 10
    }
    if ($null -ne $Body) {
        $params.Body = ($Body | ConvertTo-Json -Compress)
        $params.ContentType = 'application/json'
    }
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            $r = Invoke-WebRequest @params
            $status = [int]$r.StatusCode
            $content = $r.Content
            $respHeaders = $r.Headers
        } catch [System.Net.WebException] {
            $resp = $_.Exception.Response
            if ($null -eq $resp) { throw }
            $status = [int]$resp.StatusCode
            $content = $_.ErrorDetails.Message
            $respHeaders = @{}
            foreach ($key in $resp.Headers.AllKeys) { $respHeaders[$key] = $resp.Headers[$key] }
        }
        # A well-behaved client honours 429 + Retry-After instead of failing (or hammering).
        # This matters when the smoke test is run several times within a minute.
        if ($status -ne 429 -or $attempt -eq 3) { break }
        $wait = 10
        if ($respHeaders['Retry-After']) { $wait = [math]::Min(60, [int]$respHeaders['Retry-After']) }
        Write-Warn "rate limit reached on $Path; waiting $wait s (Retry-After)"
        Start-Sleep -Seconds $wait
    }
    $json = $null
    if ($content) { try { $json = $content | ConvertFrom-Json } catch { $json = $null } }
    [pscustomobject]@{ Status = $status; Body = $json; Headers = $respHeaders }
}

function Assert-That {
    param([bool]$Condition, [string]$Name, [string]$Detail = '')
    if ($Condition) {
        Write-Ok $Name
    } else {
        Write-Fail "$Name $Detail"
        $script:failures++
    }
}

# --------------------------------------------------------------------------- phase 2
Write-Step 'Gateway and auth-service health'
Assert-That (Test-ServiceHealth -Port 8000) 'api-gateway /health'
Assert-That (Test-ServiceHealth -Port 8001) 'auth-service /health'

Write-Step 'Register -> login -> me -> refresh -> reuse detection -> logout'
$email = "smoke.$([guid]::NewGuid().ToString('N').Substring(0, 8))@example.in"
$password = 'Smoke@12345'

$reg = Invoke-Api POST '/api/v1/auth/register' @{ email = $email; password = $password; full_name = 'Smoke Test' } @{ 'X-Request-ID' = 'smoke-register-1' }
Assert-That ($reg.Status -eq 201) 'register returns 201' "(got $($reg.Status))"
Assert-That ($reg.Headers['X-Request-ID'] -eq 'smoke-register-1') 'request id echoed through gateway'

$dup = Invoke-Api POST '/api/v1/auth/register' @{ email = $email; password = $password; full_name = 'Smoke Test' }
Assert-That ($dup.Status -eq 409 -and $dup.Body.error.code -eq 'EMAIL_TAKEN') 'duplicate email is 409 EMAIL_TAKEN'

$bad = Invoke-Api POST '/api/v1/auth/login' @{ email = $email; password = 'Wrong@12345' }
Assert-That ($bad.Status -eq 401 -and $bad.Body.error.code -eq 'INVALID_CREDENTIALS') 'wrong password is 401'

$login = Invoke-Api POST '/api/v1/auth/login' @{ email = $email; password = $password }
Assert-That ($login.Status -eq 200) 'login returns 200'
$access = $login.Body.tokens.access_token
$refresh = $login.Body.tokens.refresh_token

$me = Invoke-Api GET '/api/v1/auth/me' $null @{ Authorization = "Bearer $access" }
Assert-That ($me.Status -eq 200 -and $me.Body.email -eq $email) '/me returns the logged-in user'

$anon = Invoke-Api GET '/api/v1/auth/me'
Assert-That ($anon.Status -eq 401 -and $anon.Body.error.code -eq 'AUTH_REQUIRED') '/me without token is 401'

$rotated = Invoke-Api POST '/api/v1/auth/refresh' @{ refresh_token = $refresh }
Assert-That ($rotated.Status -eq 200 -and $rotated.Body.refresh_token -ne $refresh) 'refresh rotates the token'

$reuse = Invoke-Api POST '/api/v1/auth/refresh' @{ refresh_token = $refresh }
Assert-That ($reuse.Status -eq 401 -and $reuse.Body.error.code -eq 'REFRESH_TOKEN_REUSED') 'reusing an old refresh token is rejected'

$again = Invoke-Api POST '/api/v1/auth/login' @{ email = 'demo@insurewise.in'; password = 'Password@123' }
Assert-That ($again.Status -eq 200) 'seeded demo user can log in'
$logout = Invoke-Api POST '/api/v1/auth/logout' @{ refresh_token = $again.Body.tokens.refresh_token }
Assert-That ($logout.Status -eq 204) 'logout returns 204'

Write-Step 'Security boundaries'
$internal = Invoke-Api GET '/api/v1/internal/users/1'
Assert-That ($internal.Status -eq 404) 'internal routes are not exposed by the gateway'

$direct = Invoke-Api POST '/api/v1/auth/login' @{ email = $email; password = $password } -BaseUrl 'http://127.0.0.1:8001'
Assert-That ($direct.Status -eq 401 -and $direct.Body.error.code -eq 'INVALID_INTERNAL_KEY') 'auth-service rejects calls that bypass the gateway'

$spoof = Invoke-Api GET '/api/v1/auth/me' $null @{ 'X-User-Id' = '1' }
Assert-That ($spoof.Status -eq 401) 'spoofed X-User-Id is ignored'

# --------------------------------------------------------------------------- phase 3
Write-Step 'Catalogue (through the gateway)'
Assert-That (Test-ServiceHealth -Port 8002) 'catalogue-service /health'

$list = Invoke-Api GET '/api/v1/catalogue/products?category=health&page_size=5'
Assert-That ($list.Status -eq 200 -and $list.Body.total -eq 19) 'health products listed (19)' "(got $($list.Body.total))"
Assert-That ($list.Headers['Cache-Control'] -like 'public*') 'catalogue reads are cacheable'

$detail = Invoke-Api GET '/api/v1/catalogue/products/suraksha-family-shield'
Assert-That ($detail.Status -eq 200 -and $detail.Body.feature_list.Count -ge 5) 'product detail with plain-language features'

$cmp = Invoke-Api GET '/api/v1/catalogue/compare?slugs=suraksha-arogya-secure,jeevani-arogya-secure,prithvi-arogya-secure'
Assert-That ($cmp.Status -eq 200 -and $cmp.Body.products.Count -eq 3) 'compare three health plans'

$mixed = Invoke-Api GET '/api/v1/catalogue/compare?slugs=suraksha-arogya-secure,abhay-life-smart-term'
Assert-That ($mixed.Status -eq 422 -and $mixed.Body.error.code -eq 'MIXED_CATEGORIES') 'comparing health with term life is refused'

$hq = Invoke-Api POST '/api/v1/catalogue/products/suraksha-family-shield/quote' @{ category = 'health'; eldest_member_age = 34; adults = 2; children = 1; sum_insured_paise = 1000000000 }
Assert-That ($hq.Status -eq 200 -and $hq.Body.total_premium_paise -gt 0 -and $hq.Body.gst_paise -eq 0) 'health quote (GST-exempt)'

$mq = Invoke-Api POST '/api/v1/catalogue/products/suraksha-car-protect-comprehensive/quote' @{ category = 'motor_car'; idv_paise = 60000000; vehicle_age_years = 3; engine_cc = 1197; ncb_percent = 20 }
Assert-That ($mq.Status -eq 200 -and $mq.Body.gst_rate_bps -eq 1800) 'car quote (18% GST)'

$badq = Invoke-Api POST '/api/v1/catalogue/products/suraksha-arogya-secure/quote' @{ category = 'health'; eldest_member_age = 75; sum_insured_paise = 50000000 }
Assert-That ($badq.Status -eq 422 -and $badq.Body.error.code -eq 'AGE_NOT_ELIGIBLE') 'ineligible age is explained (422)'

Write-Step 'Vehicle insurance status (through the gateway, no login)'
Assert-That (Test-ServiceHealth -Port 8004) 'vehicle-status-service /health'
$expected = [ordered]@{ 'MH12AB1234' = 'active'; 'KA05MJ2024' = 'expiring_soon'; 'DL3CAB0001' = 'expired'; 'TN09XY9999' = 'not_insured' }
foreach ($number in $expected.Keys) {
    $v = Invoke-Api GET "/api/v1/vehicles/$number/insurance-status"
    Assert-That ($v.Status -eq 200 -and $v.Body.status -eq $expected[$number]) "$number is $($expected[$number])" "(got $($v.Status) $($v.Body.status))"
}
$friendly = Invoke-Api GET '/api/v1/vehicles/mh-12-ab-1234/insurance-status'
Assert-That ($friendly.Status -eq 200 -and $friendly.Body.registration_number -eq 'MH12AB1234') 'lower-case number with dashes is normalised'
$invalid = Invoke-Api GET '/api/v1/vehicles/NOTAPLATE/insurance-status'
Assert-That ($invalid.Status -eq 422 -and $invalid.Body.error.code -eq 'INVALID_REGISTRATION_NUMBER') 'malformed number is 422'
$unknown = Invoke-Api GET '/api/v1/vehicles/KA01AB0001/insurance-status'
Assert-That ($unknown.Status -eq 404 -and $unknown.Body.error.code -eq 'VEHICLE_NOT_FOUND') 'unknown vehicle is 404'

$directCat = Invoke-Api GET '/api/v1/catalogue/products' -BaseUrl 'http://127.0.0.1:8002'
$directVeh = Invoke-Api GET '/api/v1/vehicles/MH12AB1234/insurance-status' -BaseUrl 'http://127.0.0.1:8004'
Assert-That ($directCat.Status -eq 401 -and $directVeh.Status -eq 401) 'catalogue and vehicle services reject calls that bypass the gateway'

# --------------------------------------------------------------------------- phase 4
Write-Step 'Policy analyzer (through the gateway)'
Assert-That (Test-ServiceHealth -Port 8003) 'policy-analyzer-service /health'

function Send-Pdf {
    <#
    Upload a file as multipart/form-data. Windows PowerShell 5.1's Invoke-WebRequest has
    no -Form parameter, so we use .NET's HttpClient directly.
    #>
    param([string]$Path, [hashtable]$Headers = @{})
    Add-Type -AssemblyName System.Net.Http
    $client = New-Object System.Net.Http.HttpClient
    try {
        foreach ($key in $Headers.Keys) { $client.DefaultRequestHeaders.Add($key, $Headers[$key]) }
        $bytes = [System.IO.File]::ReadAllBytes($Path)
        for ($attempt = 1; $attempt -le 2; $attempt++) {
            # A multipart body can only be sent once, so build it fresh for every attempt.
            $form = New-Object System.Net.Http.MultipartFormDataContent
            $fileContent = New-Object System.Net.Http.ByteArrayContent(, $bytes)
            $fileContent.Headers.ContentType = [System.Net.Http.Headers.MediaTypeHeaderValue]::Parse('application/pdf')
            $form.Add($fileContent, 'file', [System.IO.Path]::GetFileName($Path))
            $resp = $client.PostAsync("$Gateway/api/v1/analyzer/analyses", $form).Result
            if ([int]$resp.StatusCode -ne 429 -or $attempt -eq 2) { break }
            # Rate-limited (e.g. smoke test run twice in a minute): honour Retry-After, retry once.
            $wait = 10
            if ($resp.Headers.RetryAfter -and $resp.Headers.RetryAfter.Delta) {
                $wait = [math]::Min(60, [int]$resp.Headers.RetryAfter.Delta.TotalSeconds)
            }
            Write-Warn "upload rate limit reached; waiting $wait s as the gateway asked (Retry-After)"
            Start-Sleep -Seconds $wait
        }
        $text = $resp.Content.ReadAsStringAsync().Result
        $json = $null
        try { $json = $text | ConvertFrom-Json } catch { $json = $null }
        [pscustomobject]@{ Status = [int]$resp.StatusCode; Body = $json }
    } finally {
        $client.Dispose()
    }
}

$samples = Join-Path $RepoRoot 'data\sample-policies'
$healthPdf = Join-Path $samples 'health_02_budget.pdf'
if (-not (Test-Path $healthPdf)) {
    Write-Fail "sample PDFs missing: run the analyzer seed (python -m app.seed) first"
    $script:failures++
} else {
    $guest = Send-Pdf $healthPdf
    $copay = $guest.Body.findings | Where-Object { $_.rule_id -eq 'copayment' }
    Assert-That ($guest.Status -eq 200 -and -not $guest.Body.saved) 'guest analysis returns a report, not saved'
    Assert-That ($copay.value -eq '20%' -and $copay.severity -eq 'high') 'hidden 20% co-payment found and flagged high'
    Assert-That ($guest.Body.summary.counts.high -ge 3) 'summary counts serious clauses'

    $motor = Send-Pdf (Join-Path $samples 'motor_01_car_comprehensive.pdf')
    Assert-That ($motor.Status -eq 200 -and $motor.Body.policy_type -eq 'motor') 'motor policy detected automatically'

    $minimal = Send-Pdf (Join-Path $samples 'health_06_minimal.pdf')
    Assert-That ($minimal.Body.not_found.Count -ge 4) 'missing key clauses are listed as "ask your insurer"'

    $notPdf = Join-Path $samples 'health_02_budget.expected.json'
    $bad = Send-Pdf $notPdf
    Assert-That ($bad.Status -eq 422 -and $bad.Body.error.code -eq 'NOT_A_PDF') 'non-PDF upload rejected (magic bytes)'

    $token = (Invoke-Api POST '/api/v1/auth/login' @{ email = 'demo@insurewise.in'; password = 'Password@123' }).Body.tokens.access_token
    $saved = Send-Pdf $healthPdf @{ Authorization = "Bearer $token" }
    Assert-That ($saved.Status -eq 201 -and $saved.Body.saved) 'logged-in analysis is saved (201)'
    $history = Invoke-Api GET '/api/v1/analyzer/analyses' $null @{ Authorization = "Bearer $token" }
    Assert-That ($history.Status -eq 200 -and $history.Body.total -ge 1) 'history lists saved reports'
    $del = Invoke-Api DELETE "/api/v1/analyzer/analyses/$($saved.Body.id)" $null @{ Authorization = "Bearer $token" }
    Assert-That ($del.Status -eq 204) 'a saved report can be deleted'
    $anonHistory = Invoke-Api GET '/api/v1/analyzer/analyses'
    Assert-That ($anonHistory.Status -eq 401) 'history needs login'
}

# --------------------------------------------------------------------------- phase 5
Write-Step 'Coverage advisor (through the gateway; advisor calls catalogue directly)'
Assert-That (Test-ServiceHealth -Port 8005) 'coverage-advisor-service /health'

$family = @{
    age = 29; city_tier = 'metro'
    annual_income_paise = 180000000; monthly_expenses_paise = 6000000
    has_spouse = $true; children_ages = @(2)
    home_loan_paise = 400000000; liquid_savings_paise = 30000000
    owns_car = $true; car_age_years = 2
}
$plan = Invoke-Api POST '/api/v1/advisor/plans' $family
Assert-That ($plan.Status -eq 200 -and $plan.Body.life.recommended_cover_paise -eq 1700000000) 'family plan: Rs 1.7 crore term cover (hand-checked figure)'
Assert-That ($plan.Body.health.family_cover_paise -eq 200000000) 'family plan: Rs 20 lakh health cover'
# This is the real advisor -> catalogue contract check: unit tests use fakes.
Assert-That ($plan.Body.suggestions.available -and $plan.Body.suggestions.life.Count -ge 1 -and $plan.Body.suggestions.health.Count -ge 1) 'live product suggestions priced by catalogue-service'

$single = Invoke-Api POST '/api/v1/advisor/plans' @{ age = 24; city_tier = 'tier2'; annual_income_paise = 90000000; monthly_expenses_paise = 2500000 }
Assert-That ($single.Status -eq 200 -and -not $single.Body.life.needed) 'single, no dependants: told life cover is not needed yet'

$badPlan = Invoke-Api POST '/api/v1/advisor/plans' @{ age = 15; annual_income_paise = 1; monthly_expenses_paise = 1 }
Assert-That ($badPlan.Status -eq 422) 'invalid questionnaire rejected (422)'

$assume = Invoke-Api GET '/api/v1/advisor/assumptions'
Assert-That ($assume.Status -eq 200 -and $assume.Body.values.inflation_percent) 'assumptions are published'

$token = (Invoke-Api POST '/api/v1/auth/login' @{ email = 'demo@insurewise.in'; password = 'Password@123' }).Body.tokens.access_token
$auth = @{ Authorization = "Bearer $token" }
$savedPlan = Invoke-Api POST '/api/v1/advisor/plans' $family $auth
Assert-That ($savedPlan.Status -eq 201 -and $savedPlan.Body.saved) 'logged-in plan is saved (201)'
$plans = Invoke-Api GET '/api/v1/advisor/plans' $null $auth
Assert-That ($plans.Status -eq 200 -and $plans.Body.total -ge 2) 'plan history includes the seeded and the new plan'
$delPlan = Invoke-Api DELETE "/api/v1/advisor/plans/$($savedPlan.Body.id)" $null $auth
Assert-That ($delPlan.Status -eq 204) 'a saved plan can be deleted'

# --------------------------------------------------------------------------- phase 6
Write-Step 'Buy a policy: order -> payment -> signed webhook -> policy -> emails'
foreach ($port in 8006, 8007, 8008) { Assert-That (Test-ServiceHealth -Port $port) "service on port $port /health" }

$token = (Invoke-Api POST '/api/v1/auth/login' @{ email = 'demo@insurewise.in'; password = 'Password@123' }).Body.tokens.access_token
$auth = @{ Authorization = "Bearer $token" }
$age = 34
$healthOrder = @{
    product_slug = 'prithvi-family-shield'
    # Rs 20 lakh = 20 x 1,00,000 rupees x 100 paise = 200,000,000 paise
    quote = @{ category = 'health'; eldest_member_age = $age; adults = 2; children = 1; sum_insured_paise = 200000000 }
    proposer = @{ full_name = 'Demo Customer'; date_of_birth = ('{0}-01-01' -f ((Get-Date).Year - $age)); phone = '9876543210' }
}
$key = "smoke-$([guid]::NewGuid().ToString('N'))"
$created = Invoke-Api POST '/api/v1/orders' $healthOrder ($auth + @{ 'Idempotency-Key' = $key })
Assert-That ($created.Status -eq 201 -and $created.Body.status -eq 'pending_payment' -and $created.Body.payment.intent_id) 'order created, priced by catalogue, payment started' "(got $($created.Status))"
$replay = Invoke-Api POST '/api/v1/orders' $healthOrder ($auth + @{ 'Idempotency-Key' = $key })
Assert-That ($replay.Status -eq 200 -and $replay.Body.id -eq $created.Body.id) 'same Idempotency-Key returns the same order (no double purchase)'
$noKey = Invoke-Api POST '/api/v1/orders' $healthOrder $auth
Assert-That ($noKey.Status -eq 422) 'buying without an Idempotency-Key is refused'

$methods = Invoke-Api GET '/api/v1/payments/methods' $null $auth
Assert-That ($methods.Status -eq 200 -and $methods.Body.Count -ge 4) 'test payment methods listed'
$paid = Invoke-Api POST "/api/v1/payments/intents/$($created.Body.payment.intent_id)/confirm" @{ payment_method = 'upi_test_success' } $auth
Assert-That ($paid.Status -eq 200 -and $paid.Body.status -eq 'succeeded') 'payment succeeded (simulated UPI)'
$issued = Invoke-Api GET "/api/v1/orders/$($created.Body.id)" $null $auth
Assert-That ($issued.Body.status -eq 'issued' -and $issued.Body.policy.number -like 'IW/HLT/*') "policy issued via signed webhook ($($issued.Body.policy.number))"

# Emails are sent in the background after each response: allow a moment for them.
$templates = @()
for ($i = 0; $i -lt 10 -and -not ($templates -contains 'policy_issued' -and $templates -contains 'payment_receipt'); $i++) {
    Start-Sleep -Milliseconds 300
    $templates = @((Invoke-Api GET '/api/v1/notifications' $null $auth).Body.items | ForEach-Object { $_.template })
}
Assert-That ($templates -contains 'policy_issued' -and $templates -contains 'payment_receipt') 'policy and receipt emails delivered to the inbox'

$refund = Invoke-Api POST "/api/v1/orders/$($created.Body.id)/cancel" $null $auth
Assert-That ($refund.Status -eq 200 -and $refund.Body.status -eq 'refunded' -and $refund.Body.refunded_paise -gt 0) 'free-look cancellation refunded'

$termOrder = @{
    product_slug = 'abhay-life-smart-term'
    quote = @{ category = 'term_life'; age = 30; cover_paise = 1000000000; term_years = 30 }
    proposer = @{ full_name = 'Demo Customer'; date_of_birth = ('{0}-01-01' -f ((Get-Date).Year - 30)); phone = '9876543210' }
    nominee = @{ full_name = 'Demo Nominee'; relationship = 'spouse' }
}
$second = Invoke-Api POST '/api/v1/orders' $termOrder ($auth + @{ 'Idempotency-Key' = "smoke-$([guid]::NewGuid().ToString('N'))" })
$declined = Invoke-Api POST "/api/v1/payments/intents/$($second.Body.payment.intent_id)/confirm" @{ payment_method = 'card_test_declined' } $auth
$afterDecline = Invoke-Api GET "/api/v1/orders/$($second.Body.id)" $null $auth
Assert-That ($declined.Body.status -eq 'failed' -and $afterDecline.Body.status -eq 'payment_failed') 'declined card: order marked payment_failed'
$retry = Invoke-Api POST "/api/v1/orders/$($second.Body.id)/payment" $null $auth
$paid2 = Invoke-Api POST "/api/v1/payments/intents/$($retry.Body.payment.intent_id)/confirm" @{ payment_method = 'card_test_success' } $auth
$final2 = Invoke-Api GET "/api/v1/orders/$($second.Body.id)" $null $auth
Assert-That ($paid2.Body.status -eq 'succeeded' -and $final2.Body.status -eq 'issued' -and $final2.Body.policy.number -like 'IW/TRM/*') 'retry with a new payment succeeded: term policy issued'

$hook = Invoke-Api POST '/api/v1/internal/payment-events' @{ id = 'evt_forged' }
Assert-That ($hook.Status -eq 404) 'payment webhook is not reachable from outside'
$outbox = Join-Path $RepoRoot 'services\notification-service\outbox'
Assert-That (@(Get-ChildItem $outbox -Filter *.eml -ErrorAction SilentlyContinue).Count -ge 2) 'emails written as .eml files in the local outbox'

Write-Step 'Claims (through the gateway)'
Assert-That (Test-ServiceHealth -Port 8010) 'claims-service /health'
$req = Invoke-Api GET '/api/v1/claims/requirements' $null $auth
Assert-That ($req.Status -eq 200 -and $req.Body.claim_types.Count -eq 3) 'claim types, fields and documents (3 types)'
$mine = Invoke-Api GET '/api/v1/claims' $null $auth
Assert-That ($mine.Status -eq 200) 'customer can list their claims'
$queue = Invoke-Api GET '/api/v1/claims/admin/claims' $null $auth
Assert-That ($queue.Status -eq 403) 'claims queue is for administrators only'
$anonClaims = Invoke-Api GET '/api/v1/claims'
Assert-That ($anonClaims.Status -eq 401) 'claims need a login'

Write-Step 'e-KYC (through the gateway)'
Assert-That (Test-ServiceHealth -Port 8011) 'kyc-service /health'
$kreq = Invoke-Api GET '/api/v1/kyc/requirements' $null $auth
Assert-That ($kreq.Status -eq 200 -and $kreq.Body.id_types.Count -eq 5) 'KYC ID types (5)'
$kqueue = Invoke-Api GET '/api/v1/kyc/admin/applications' $null $auth
Assert-That ($kqueue.Status -eq 403) 'KYC review queue is for administrators only'
$kanon = Invoke-Api GET '/api/v1/kyc/me'
Assert-That ($kanon.Status -eq 401) 'KYC needs a login'

# --------------------------------------------------------------------------- summary
Write-Step 'Result'
if ($script:failures -gt 0) {
    Write-Fail "$($script:failures) smoke check(s) failed."
    exit 1
}
Write-Ok 'All smoke checks passed.'
