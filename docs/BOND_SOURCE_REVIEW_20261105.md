# W12 공식 원본과 기존 proxy의 차이

11월 4일 저자 [공식 홈페이지](https://sites.google.com/view/carolin-pflueger/home)가 연결한
[2026-10-12 workbook](https://cpflueger.github.io/carolinpflueger_repository/Figures_data_2026-10-12.xlsx)을
공개 TLS 경로에서 한 번 확보해 별도 연구 폴더에 보존했다. 원본은 96,838 bytes,
SHA256 0c6d832b800594a298bad6770283129410a9a46f0078a4d6b90d64ecee40b2ae다.
구 5월 자료·실패본·capsule/hash는 교체하지 않았다. 계좌/투자 비공개 자료는 외부로 보내지 않았다.

## 확인한 범위

ZIP/XML을 실행하지 않고 읽어 분기 세 sheet의 각 228개 라벨(1970Q1~2026Q4) 중복/공백 0을 확인했다.
MA는 표시 분기를 제외한 이전 12분기의 평균이다. 표시 raw 값으로 9계열 1,213개 MA를 대조한
최대 차이는 0.000075였다. 0.0001은 표시 반올림 진단 범위이며 전략 수용 기준이 아니다.
명목=실질+인플레 표시값 차이도 약 0.0001 이내다. 원본의 반올림 전 수치 일치를 인증하지 않는다.

일별 sheet는 2021-01-01~2026-10-09의 2,108개 달력일이며 주말 602개를 포함한다.
거래일/독립 관측 2,108건으로 세지 않는다. 2026Q4의 라벨/일부 raw가 있어도 당시 완료 분기가 아니다.
저자의 Validation sheet는 저자 측 결과이며 이번의 독립 일별 회귀 재현이 아니다.

기존 코드는 SPY의 단순 수익률과 DGS10/DFII10/T10YIE의 공통 관측일에 대한 근사 계산이다.
공식 원본/논문은 S&P 500, GSW zero-coupon과 초기 DGS10 보완, inflation swap 및 구간별 breakeven,
달력일 lag와 일별 log 수익률을 설명한다. 원천·반환 방식·결측/lag·분기 라벨을 먼저 맞춰야 한다.
따라서 기존 PHASE61의 ‘공식 재현식’이라는 제목을 exact 재현 완료 근거로 사용하지 않는다.
기존 계산/threshold/생산 목표는 변경하지 않았다. 진행 중 분기 제외라는 원칙을 단순히 한 분기 이동시키지 않는다.

저자 공식 replication ZIP 확보는 보호 검사 중 AssertionError로 중단됐으나 메시지가 비어 있다.
어느 조건에서 중단됐는지, ZIP magic 검사에 도달했는지는 미확인이다. 파일 형식 불일치를 원인으로 단정하지 않는다.
별도 HEAD 진단의 최종 응답은 JSON이었지만 GET 본문 형식을 증명하지 않는다.
ZIP/raw_data/Methodology/실행 코드 내용은 읽지 못했으며 미확인이다. 재시도·우회 실행하지 않았다.
독립 daily raw 재현·기관/원천 진위·당시 공개 vintage·장기 비용/OOS·독립 위기·252거래일 관찰은 남는다.
공식 논문: [2026-05-29 원본](https://cpflueger.github.io/carolinpflueger_repository/CampbellPfluegerViceira_ARFE_20260529.pdf).

### 11/5 후속 제한 확보

첫 1KB/중앙 디렉터리의 Range 응답으로 공개 ZIP 297,434,584 bytes·108개 항목을 확인했다.
전체를 받지 않고 같은 ETag/크기와 local header·member CRC를 대조해 README와
2a_smoothing_us.do·3_construct_US_BS_data.do·4b_plots.do 네 파일(총 35,412 bytes)만 보존했다.
프로그램은 실행하지 않았다. 초회 실패의 정확한 guard 위치는 여전히 미확인이다.
앞 단락의 미열람은 초회 확보 시점 기록이며 후속 네 텍스트에만 읽기 범위를 넓혔다.

원본은 tsset date 뒤 window(90) rolling과 calendar lag·이전 12분기 MA를 사용한다.
[Stata 공식 설명](https://www.stata.com/manuals/tsrolling.pdf)의 window는 달력 기간이며 관측수와 다를 수 있다.
따라서 현재 코드의 공통 관측 90개를 공식 90일 창과 동일하게 인증하지 않는다.
README는 Bloomberg·GFD·연준 등의 raw 원천 확보와 paper_mode 설정을 구분한다.
raw 전체·자료 사용권/원천 진위·정확한 vintage·독립 daily 회귀/OOS는 여전히 미검증이다.
ZIP 전체 SHA를 만들거나 부분 파일을 전체 ZIP 확보/복원 성공으로 표시하지 않는다.

## 실제 증거

G:\내 드라이브\시장 상황 분석\chronos-bond-reproduction-20261104-6baf20d9의
acquisition-receipt.json·official-workbook-review.json·inspect_official_workbook.py·W12_SOURCE_REVIEW.md를 따른다.
검토 script는 고정 SHA·원본 bytes와 source/script identity를 보존하며 DB/네트워크를 사용하지 않는다.
ZIP 실패 해석은 replication-acquisition-interpretation.json/W12_REVIEW_CORRECTION_20261105.md가 정본이다.
후속 제한 확보는 replication-directory-range-review.json/replication-selected-text-receipt.json과
selected-replication-sources의 네 원본을 따른다. 필요한 부분만 정적으로 읽으며 실행/일괄 추출하지 않았다.
처음 현재 분기를 포함한 비교는 기각한 가설 진단으로 따로 보존했다. 이전 12분기 검사와 혼합하지 않는다.
이번 원본 내부 검사를 기존 overlay exact 재현·생산 수용·승격으로 판정하지 않는다.
