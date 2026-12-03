# DART snapshot downloader (unlisted-stock-agent)
# Also downloads key financial accounts (fnlttSinglAcnt). Takes about 4 minutes.
# Waits 1.5s between requests (~40/min, below the DART limit of 100/min).
# The API key is only typed in, never saved to a file.
# ASCII only on purpose: Windows PowerShell 5.1 misreads Korean text in files without a BOM.

$key = Read-Host "Paste your DART API key and press Enter"
$dir = "$env:USERPROFILE\Downloads\dart_snapshot"
Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $dir | Out-Null

$codes = @("01153956","01137727","01753163","01861657","01957608","01519611","01735486","01609598",
           "01649675","01786541","01726910","01966077","01310241","01212921","00907864","01028322")
$end   = (Get-Date).ToString("yyyyMMdd")
$bgn   = (Get-Date).AddDays(-730).ToString("yyyyMMdd")
$bgn90 = (Get-Date).AddDays(-89).ToString("yyyyMMdd")
$api   = "https://opendart.fss.or.kr/api"
$thisYear = (Get-Date).Year
$lastYear = $thisYear - 1

function Get-Dart($name, $url) {
    curl.exe -s -o "$dir\$name" $url
    Start-Sleep -Milliseconds 1500
}

function Get-Pages($file) {
    try { return [int]((Get-Content -Raw -Encoding UTF8 "$dir\$file" | ConvertFrom-Json).total_page) }
    catch { return 1 }
}

$i = 0
foreach ($c in $codes) {
    $i++
    Get-Dart "company_$c.json" "$api/company.json?crtfc_key=$key&corp_code=$c"
    foreach ($p in 1..3) {
        $file = "list_$($c)_$p.json"
        Get-Dart $file "$api/list.json?crtfc_key=$key&corp_code=$c&bgn_de=$bgn&end_de=$end&page_count=100&page_no=$p"
        if ($p -ge (Get-Pages $file)) { break }
    }
    # Financials: last year annual report + this year Q3 / half / Q1 (only companies filing periodic reports have data)
    foreach ($t in @(@($lastYear,"11011"), @($thisYear,"11014"), @($thisYear,"11012"), @($thisYear,"11013"))) {
        Get-Dart "fin_$($c)_$($t[0])_$($t[1]).json" "$api/fnlttSinglAcnt.json?crtfc_key=$key&corp_code=$c&bsns_year=$($t[0])&reprt_code=$($t[1])"
    }
    Write-Host "[$i/$($codes.Count)] $c done"
}

foreach ($p in 1..3) {
    $file = "offer_$p.json"
    Get-Dart $file "$api/list.json?crtfc_key=$key&bgn_de=$bgn90&end_de=$end&pblntf_ty=C&pblntf_detail_ty=C001&page_count=100&page_no=$p"
    if ($p -ge (Get-Pages $file)) { break }
}
Write-Host "Offerings list done"

Compress-Archive -Force -Path "$dir\*" -DestinationPath "$env:USERPROFILE\Downloads\dart_snapshot.zip"
Write-Host ""
Write-Host "ALL DONE: attach Downloads\dart_snapshot.zip to the chat" -ForegroundColor Green
