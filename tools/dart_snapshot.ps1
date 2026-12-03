# DART 저장 데이터 받기 (비상장 주식투자 도움 에이전트)
# (12/03 추가) 재무 주요계정도 함께 받습니다. 전체 약 4분 걸려요.
# 요청마다 1.5초씩 쉬어서 분당 약 40회만 요청합니다. (DART 1분 100회 제한 준수)
# 인증키는 화면에서 입력받기만 하고 파일에 저장하지 않습니다.

$key = Read-Host "DART 인증키를 붙여 넣고 엔터"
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
    # 재무 주요계정: 작년 사업보고서 + 올해 3분기·반기·1분기 (사업·분기보고서를 내는 회사만 숫자가 있음)
    foreach ($t in @(@($lastYear,"11011"), @($thisYear,"11014"), @($thisYear,"11012"), @($thisYear,"11013"))) {
        Get-Dart "fin_$($c)_$($t[0])_$($t[1]).json" "$api/fnlttSinglAcnt.json?crtfc_key=$key&corp_code=$c&bsns_year=$($t[0])&reprt_code=$($t[1])"
    }
    Write-Host "[$i/$($codes.Count)] $c 완료"
}

foreach ($p in 1..3) {
    $file = "offer_$p.json"
    Get-Dart $file "$api/list.json?crtfc_key=$key&bgn_de=$bgn90&end_de=$end&pblntf_ty=C&pblntf_detail_ty=C001&page_count=100&page_no=$p"
    if ($p -ge (Get-Pages $file)) { break }
}
Write-Host "증권신고서 목록 완료"

Compress-Archive -Force -Path "$dir\*" -DestinationPath "$env:USERPROFILE\Downloads\dart_snapshot.zip"
Write-Host ""
Write-Host "모두 완료: 다운로드 폴더의 dart_snapshot.zip 을 채팅에 첨부해 주세요" -ForegroundColor Green
