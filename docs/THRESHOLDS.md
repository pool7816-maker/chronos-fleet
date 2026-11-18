# 크로노스 함대 — 유효 임계값 표 (자동 생성)

> ⚠️ **이 파일은 `gen_threshold_table.py` 가 config.py 에서 생성한다 — 직접 수정 금지.**
> 코드(config.py)가 단일 진실원천(§47). 인수인계서 §2 본문과 다르면 이 표가 맞다.
> 적응형 지표(SKEW/TNX/UMCSENT 등 BUFFER 계열)는 런타임 롤링 3년 분위수가 기본 임계를 덮어쓴다 (§39 — 여기 값은 base).
> **권한 범위:** 현재 생산 판단과 목표 구조는 `adaptive_growth_v2`다. `PORTFOLIO_TICKERS`는 보관된 `legacy_v5` 역사 replay 표이며 현재 주문 권한이 없다. 어느 숫자도 정책 권한·DecisionPacket·canonical plan·사용자 승인 없이 정수 주문으로 해석하지 않는다.

## §2-D MDD 딥바이 단계 — `MDD_LEVELS`
*QQQ 52주 MDD 격발 사다리*

| 키 | 값 |
|---|---|
| level1 | -0.1 |
| level_alert | -0.15 |
| level2 | -0.2 |
| level3 | -0.3 |

## §3-A VIX 기상도 — `VIX_WEATHER`
*순항/경계/주의/태풍 (Layer 0 교차 판정)*

| 키 | 값 |
|---|---|
| cruise | 20 |
| caution | 26 |
| danger | 38 |
| emergency | 48 |

## Annex D Layer 0 조기경보 — `LAYER0_THRESHOLDS`
*ICSA/NFCI/VIX텀/Indeed — 2개 이상 활성*

| 키 | 값 |
|---|---|
| icsa.trigger_pct | 0.15 |
| icsa.trigger_abs | 260000 |
| icsa.release_pct | 0.08 |
| icsa.release_abs | 240000 |
| nfci_leverage.trigger | 0 |
| nfci_leverage.trigger_weeks | 3 |
| nfci_leverage.release | -0.2 |
| nfci_leverage.release_weeks | 2 |
| vix_term.trigger | 1 |
| vix_term.trigger_days | 5 |
| vix_term.release | 1.05 |
| vix_term.release_days | 3 |
| indeed.trigger_yoy | -0.1 |
| indeed.release_yoy | -0.05 |
| active_threshold | 2 |

## Annex D Layer 1 확정판정 — `LAYER1_THRESHOLDS`
*샴룰/HY/MOVE/QQQ_SMA120 — 2개 이상 Red*

| 키 | 값 |
|---|---|
| sahm.trigger | 0.5 |
| sahm.release | 0.3 |
| hy.trigger | 6 |
| hy.release | 5 |
| move.trigger | 130 |
| move.release | 110 |
| qqq_sma120.trigger_days | 5 |
| qqq_sma120.release_days | 10 |
| active_threshold | 2 |

## §2-D Crisis Type 분류 — `CRISIS_TYPE_THRESHOLDS`
*Type 1/2/3 판별 임계*

| 키 | 값 |
|---|---|
| qqq_mdd_trigger | -0.1 |
| type1_spy_mdd | -0.1 |
| type1_iwm_mdd | -0.1 |
| type2_qqq_mdd | -0.15 |
| type2_spy_mdd_max | -0.1 |
| type2_qqq_spy_30d | -0.03 |
| boundary_margin | 0.015 |

## §2-E QLD 컷로스 — `QLD_CUTLOSS`
*평시 30/20 · 경계 25/15 (Layer 0 연동)*

| 키 | 값 |
|---|---|
| trigger_sma60.from_pct | 40 |
| trigger_sma60.to_pct | 30 |
| trigger_sma120.from_pct | 30 |
| trigger_sma120.to_pct | 20 |
| min_apply_pct | 20 |
| let_run_max_pct | 40 |

## 컷로스 모드 임계 — `CUTLOSS_THRESHOLDS`
*peacetime/guarded 상한*

| 키 | 값 |
|---|---|
| peacetime.tier1 | 0.3 |
| peacetime.tier2 | 0.2 |
| peacetime.no_cut_below | 0.2 |
| guarded.tier1 | 0.25 |
| guarded.tier2 | 0.15 |
| guarded.no_cut_below | 0.15 |

## §4-1 MOVE 밴드 (RSSB 관리) — `MOVE_THRESHOLDS`
*105/115 — Layer 1 의 130과 독립*

| 키 | 값 |
|---|---|
| release | 100 |
| stable | 105 |
| caution | 115 |
| trigger | 115 |
| extreme | 140 |
| rssb_target_on_trigger | 15 |
| rssb_target_normal | 20 |

## 샴룰 밴드 — `SAHM_THRESHOLDS`

| 키 | 값 |
|---|---|
| normal | 0.1 |
| watch | 0.25 |
| caution | 0.5 |
| recession | 0.5 |

## HY 스프레드 밴드 — `HY_THRESHOLDS`

| 키 | 값 |
|---|---|
| stable | 3.5 |
| watch | 4.5 |
| caution | 5 |
| danger | 6 |

## 신호등 판정 (샴+HY) — `MACRO_LIGHT_RULES`
*Green/Yellow/Yellow심화/Red*

| 키 | 값 |
|---|---|
| green.sahm_max | 0.25 |
| green.hy_max | 3.5 |
| green.desc | 샴룰 < 0.25 AND HY < 3.5% |
| yellow.sahm_range | `(0.25, 0.5)` |
| yellow.hy_range | `(3.5, 6.0)` |
| yellow.desc | 샴룰 0.25~0.5 OR HY 3.5~6.0% |
| yellow_deep.hy_range | `(5.0, 6.0)` |
| yellow_deep.sahm_max | 0.5 |
| yellow_deep.desc | HY 5.0~6.0% AND 샴룰 < 0.5 → 선발대 40%→20% |
| yellow_deep.scout_pct | 0.2 |
| red.sahm_min | 0.5 |
| red.hy_min | 6 |
| red.desc | 샴룰 ≥ 0.5 OR HY ≥ 6.0% → Red 단독 발동 |

## §4-2 SKEW Divergence — `SKEW_DIVERGENCE`
*SKEW≥150 + VIX<20, 3일 안착*

| 키 | 값 |
|---|---|
| skew_trigger | 150 |
| vix_max | 20 |
| settle_days | 3 |
| skew_release | 130 |
| vix_release | 25 |

## §4-3 VIX+MOVE Joint Defense — `VIX_MOVE_JOINT`
*VIX>30 + MOVE>115, 60일 파킹*

| 키 | 값 |
|---|---|
| vix_trigger | 30 |
| move_trigger | 115 |
| settle_days | 3 |
| auto_release_days | 60 |
| vix_early_release | 25 |
| move_early_release | 110 |
| qld_reduce_pct | 0.5 |

## §2-B SKEW 감속 — `SKEW_BRAKE`
*155 감속 / 144 복귀 (적응형 재보정 §39)*

| 키 | 값 |
|---|---|
| trigger | 155 |
| release | 144 |
| reduction_rate | 0.5 |

## 역 VIX 트리거 — `REVERSE_VIX`
*VIX>40 단독 or VIX>35+PC_EQUITY MA5*

| 키 | 값 |
|---|---|
| vix_solo | 40 |
| vix_combo | 35 |
| pc_equity_ma5 | 0.85 |
| extra_sell_pct | 15 |

## 극단 공포 합류 — `EXTREME_FEAR`
*F&G + Bull-Bear + VIX 동시*

| 키 | 값 |
|---|---|
| fear_greed_max | 20 |
| bull_bear_max | -30 |
| vix_min | 30 |

## 패닉 해소 격발 — `PANIC_RELEASE`
*선행 패닉 전제 Bullish Re-entry*

| 키 | 값 |
|---|---|
| vix_threshold | 26 |
| settle_days | 3 |
| fast_track_mdd | -0.1 |
| prior_vix_spike | 26 |
| prior_mdd | -0.1 |
| prior_lookback | 20 |

## 위기 알파 골든 시그널 — `GOLDEN_SIGNAL`
*VIX<26 + MDD<-10% + Type1·2*

| 키 | 값 |
|---|---|
| vix_max | 26 |
| mdd_max | -0.1 |
| qld_inject_pct | 0.5 |
| allowed_types | `('Type1_Systemic', 'Type2_TechSolo')` |

## 재격발 규칙 — `REFIRING_RULE`

| 키 | 값 |
|---|---|
| second_trigger.sma | 60 |
| second_trigger.vix_max | 30 |
| extreme_exception.fear_greed_max | 20 |
| extreme_exception.vix_min | 45 |

## §3-B 휩소 방지 필터 — `WHIPSAW_FILTER`

| 키 | 값 |
|---|---|
| trigger.vix_reentry | 35 |
| trigger.gear_required | `['scout_qqq', 'main_qqq', 'main_qld']` |
| release.vix_max | 35 |
| release.sma20_days | 3 |

## §4-A 모래시계 — `HOURGLASS`
*200일선 6개월 + MDD -20%*

| 키 | 값 |
|---|---|
| trigger.mdd_min | -0.2 |
| trigger.sma200_months | 6 |
| action_internal.qld_reduce | 0.05 |
| action_internal.qld_min_apply | 0.15 |
| action_internal.rssy_increase | 0.15 |
| release.desc | QQQ 주간 종가 200일선 상향 돌파 안착 |
| release.action | RSSY 5% 원복 매도 + SGOV 전량 QLD 융단 폭격 + 평시 복귀 |
| emergency_release_mdd | -0.3 |

## 인플레 특수 기동 (6-a/6-b) — `INFLATION_SPECIAL`
*KMLM/GDE 17→20% 확장*

| 키 | 값 |
|---|---|
| t10yie_trigger | 2.5 |
| wti_1m_trigger | 0.15 |
| t10yie_release | 2.3 |
| wti_1m_release | 0.05 |
| pre_expand | 0.17 |
| full_expand | 0.2 |

## §2-H 팩터 순환 — `FACTOR_ROTATION`
*AVUV↔QUAL (HY 4.5/4.0 + 모멘텀)*

| 키 | 값 |
|---|---|
| qual_entry.hy_min | 4.5 |
| qual_entry.avuv_underperform_m | 3 |
| qual_entry.avuv_underperform_m2 | 6 |
| qual_entry.action | AVUV → QUAL 스위칭 |
| avuv_entry.hy_max | 4 |
| avuv_entry.avuv_outperform_m | 3 |
| avuv_entry.avuv_outperform_m2 | 6 |
| avuv_entry.rsp_spy_rising_m | 3 |
| avuv_entry.action | QUAL → AVUV 재진입 |
| min_hold_months | 2 |
| gray_zone_hy_min | 4 |
| gray_zone_hy_max | 4.5 |

## 준 숏 SEMI 신호 — `SEMI_SIGNALS`

| 키 | 값 |
|---|---|
| signal1.vix_min | 40 |
| signal1.qqq_sma | 60 |
| signal1.kmlm_max | 0.2 |
| signal1.label | 신호1 — VIX>40+QQQ60일선↓ → KMLM Max20% |
| signal2.sahm_min | 0.5 |
| signal2.gde_kmlm_max | 0.25 |
| signal2.label | 신호2 — 샴룰≥0.5 → GDE+KMLM Max25% |
| signal3.move_min | 130 |
| signal3.hy_min | 5 |
| signal3.rssb_reduce | 0.1 |
| signal3.edv_max | 0.2 |
| signal3.label | 신호3 — MOVE≥130+HY≥5% → RSSB10%축소+EDV Max20% |

## §2-A 적립 분배 — `ACCUMULATION_SPLIT`
*70/30 승자 보급*

| 키 | 값 |
|---|---|
| rank1_pct | 0.7 |
| rank2_pct | 0.3 |

## 스마트 적립 (관찰) — `SMART_ACCUMULATION`
*변동성 역가중 미리보기 — mode=momentum 고정*

| 키 | 값 |
|---|---|
| mode | momentum |
| vol_window | 63 |
| corr_window | 60 |
| lambda_corr | 3 |
| min_days | 60 |

## §2-F 상시 TLH — `TLH_CONFIG`

| 키 | 값 |
|---|---|
| threshold_pct | 0.005 |
| threshold_krw_floor | 2500000 |
| war_mdd | -0.1 |
| exclude_tickers | `('CASH', 'SGOV')` |

## §2-C#5 연말 TLH — `YEAR_END_TLH`

| 키 | 값 |
|---|---|
| alert_month | 12 |
| recommended_day | 20 |
| final_day | 31 |

## §2-D 위기 알파 모니터링 — `CRISIS_ALPHA`

| 키 | 값 |
|---|---|
| tickers | `['KMLM', 'CTA', 'EDV']` |
| alpha_threshold_1m | 0 |
| alpha_threshold_3m | 5 |

## 시스템 스트레스 (22-A 정보성) — `SYSTEMIC_STRESS_THRESHOLDS`

| 키 | 값 |
|---|---|
| confirm | 1 |
| low | 0.5 |

## 노동 악화 복합 (22-B 정보성) — `LABOR_DETERIORATION`

| 키 | 값 |
|---|---|
| nfp_3m_weak | 100 |
| unrate_elevated | 4.5 |
| jolts_weak | 7000 |
| cont_claims_high | 1900000 |
| warn_count | 2 |
| alert_count | 3 |

## 기어 상태 — `GEAR_STATES`
*standby/scout/main (사이클 시효 GEAR_CYCLE_GRACE_DAYS)*

| 키 | 값 |
|---|---|
| standby | ⚙️ 대기(Standby)  — 딥바이 미발동 평시 |
| scout_qqq | 🛡️ 선발대(Scout)  — QQQ 1배수 매수 완료, 본대 대기 |
| main_qqq | ⚔️ 본대1차(Main1) — SGOV 절반 QQQ 투하 완료 |
| main_qld | 🚀 본대2차(Main2) — 잔여 SGOV QLD 최종 투하 완료 |

## 8-Phase 거시 임계 — `MACRO_THRESHOLDS`

| 키 | 값 |
|---|---|
| ICSA.normal | 230 |
| ICSA.caution | 260 |
| ICSA.danger | 280 |
| DFII10.loose | 0 |
| DFII10.neutral | 1.5 |
| DFII10.tight | 2 |
| PPIACO.normal | 2 |
| PPIACO.caution | 4 |
| PPIACO.danger | 6 |
| T10YIE.anchor | 2.5 |
| T10YIE.caution | 2.7 |
| T10YIE.danger | 3 |
| T5YIE.anchor | 2.3 |
| T5YIE.caution | 2.5 |
| T5YIE.danger | 2.8 |
| T10Y2Y.inversion | 0 |
| T10Y2Y.normal | 0.5 |

## 심리 지표 임계 — `SENTIMENT_THRESHOLDS`

| 키 | 값 |
|---|---|
| BULL_BEAR.extreme_bull | 30 |
| BULL_BEAR.extreme_bear | -30 |
| BofA_FMS_CASH.contrarian_buy | 5 |
| BofA_FMS_CASH.neutral_lo | 4 |
| BofA_FMS_CASH.neutral_hi | 5 |
| BofA_FMS_CASH.overheating | 3.5 |
| ISM_MANUFACTURING.expansion | 50 |
| ISM_MANUFACTURING.contraction | 47 |
| ISM_MANUFACTURING.recession | 44 |
| ISM_SERVICES.expansion | 50 |
| ISM_SERVICES.contraction | 47 |
| NY_FED_EMPIRE.contraction | 0 |
| NY_FED_EMPIRE.shock | -10 |
| NY_FED_EMPIRE.expansion | 10 |
| PHILLY_FED_MFG.contraction | 0 |
| PHILLY_FED_MFG.shock | -10 |
| PHILLY_FED_MFG.expansion | 10 |
| CFNAI.recession | -0.7 |
| CFNAI.below_avg | 0 |
| CFNAI.above_avg | 0.3 |
| CREDIT_CARD_DELINQUENCY.caution | 3.5 |
| CREDIT_CARD_DELINQUENCY.danger | 5 |
| BUFFETT_INDICATOR.overvalued | 180 |
| ATLANTA_WAGE.inflation_spiral | 4.5 |
| NFIB.slowdown | 95 |
| NFIB.contraction | 90 |
| UMCSENT.danger | 55 |
| UMCSENT.normal | 60 |

## 실질 위험노출 계수 (19-②) — `EXPOSURE_FACTORS`
*실질β/듀레이션 — 정보성 카드*

| 키 | 값 |
|---|---|
| QLD.beta | 2 |
| QLD.gross | 2 |
| QLD.dur | 0 |
| QLD.gold | 0 |
| QLD.trend | 0 |
| QLD.cash | 0 |
| QQQM.beta | 1 |
| QQQM.gross | 1 |
| QQQM.dur | 0 |
| QQQM.gold | 0 |
| QQQM.trend | 0 |
| QQQM.cash | 0 |
| RSSB.beta | 1 |
| RSSB.gross | 2 |
| RSSB.dur | 6 |
| RSSB.gold | 0 |
| RSSB.trend | 0 |
| RSSB.cash | 0 |
| RSSY.beta | 1 |
| RSSY.gross | 2 |
| RSSY.dur | 0 |
| RSSY.gold | 0 |
| RSSY.trend | 0 |
| RSSY.cash | 0 |
| GDE.beta | 0.9 |
| GDE.gross | 1.8 |
| GDE.dur | 0 |
| GDE.gold | 0.9 |
| GDE.trend | 0 |
| GDE.cash | 0 |
| EDV.beta | 0 |
| EDV.gross | 1 |
| EDV.dur | 24 |
| EDV.gold | 0 |
| EDV.trend | 0 |
| EDV.cash | 0 |
| KMLM.beta | 0 |
| KMLM.gross | 1 |
| KMLM.dur | 0 |
| KMLM.gold | 0 |
| KMLM.trend | 1 |
| KMLM.cash | 0 |
| CTA.beta | 0 |
| CTA.gross | 1 |
| CTA.dur | 0 |
| CTA.gold | 0 |
| CTA.trend | 1 |
| CTA.cash | 0 |
| AVUV.beta | 1.1 |
| AVUV.gross | 1 |
| AVUV.dur | 0 |
| AVUV.gold | 0 |
| AVUV.trend | 0 |
| AVUV.cash | 0 |
| SGOV.beta | 0 |
| SGOV.gross | 1 |
| SGOV.dur | 0.1 |
| SGOV.gold | 0 |
| SGOV.trend | 0 |
| SGOV.cash | 1 |
| _DEFAULT.beta | 1 |
| _DEFAULT.gross | 1 |
| _DEFAULT.dur | 0 |
| _DEFAULT.gold | 0 |
| _DEFAULT.trend | 0 |
| _DEFAULT.cash | 0 |

## 데이터 신뢰도 게이트 (19-①) — `DATA_QUALITY`
*ok/degraded/hold_new_buys/blocked · QQQ 가격은 완료 XNYS 세션, 나머지는 평일 경과*

| 키 | 값 |
|---|---|
| critical.VIX | 2 |
| critical.MOVE | 2 |
| critical.QQQ_PRICE | 2 |
| critical.VIX3M | 2 |
| core.SKEW | 3 |
| core.HY_SPREAD | 4 |
| core.PC_EQUITY | 4 |
| core.SAHM_RULE | 50 |
| core.ICSA | 12 |
| flatline_days | 4 |
| flatline_watch | `['VIX', 'MOVE', 'TLT', 'SKEW', 'VIX3M', 'PC_EQUITY', 'QQQ_SPY_30D_CHANGE']` |

## 상관 판정 기준 — `CORR_RULES`

| 키 | 값 |
|---|---|
| stacking.normal | `(0.4, 0.85)` |
| stacking.caution | `(0.85, 0.9)` |
| stacking.danger_hi | 0.9 |
| stacking.danger_lo | 0.4 |
| alternative.normal_max | 0.2 |
| alternative.caution | `(0.2, 0.4)` |
| alternative.danger_hi | 0.4 |
| regime_dependent.note | 레짐 판단 필요 — 단순 수치 기준 없음 |

## 비히클 건전성 (P25-Q3) — `VEHICLE_MONITOR`
*AUM/거래대금 월 1회 감시*

| 키 | 값 |
|---|---|
| aum_warn_musd | 50 |
| aum_fail_musd | 25 |
| volume_warn_musd | 0.5 |

## 반사실 그림자 원장 (P23) — `SHADOW_LEDGER`
*B0/B1 그림자 + 귀속 지평 — 관찰 전용*

| 키 | 값 |
|---|---|
| variants | `('B0_hold', 'B1_band')` |
| flow_delay_bd | 5 |
| stale_max_bd | 2 |
| horizons_bd | `(30, 90)` |
| episode_gap_bd | 7 |

## 룰 계보 (P23) — `RULE_TAXONOMY`
*rule_attribution.rule_id 단일 공급원*

| 키 | 값 |
|---|---|
| QLD_CUTLOSS_1 | §2-E 컷로스 1차 (QQQ 60일선 붕괴) |
| QLD_CUTLOSS_2 | §2-E 컷로스 2차 (QQQ 120일선 붕괴) |
| QLD_HARD_CAP | §2-E QLD 실효 상한 복귀 (거품 Z/모래시계/컷로스 min) |
| REVERSE_VIX | 역 VIX 오버슈팅 수확 |
| SEMI_SIGNAL | 준 숏 SEMI 신호 (§22-C) |
| SKEW_BRAKE | §2-B SKEW 감속 |
| MOVE_OVERRIDE | §4-1 MOVE 밴드 (RSSB 관리) |
| HOURGLASS | §4-A 모래시계 (발동·해제 포함) |
| FACTOR_ROT | §2-H 팩터 순환 AVUV↔QUAL |
| DEEPBUY_SELL | §2-D 타깃 매도 (위기 알파 수확) |
| GEAR_SCOUT | §2-D 선발대 (매도금 40% QQQ) |
| GEAR_MAIN1 | §2-D 본대 1차 격발 |
| GEAR_MAIN2 | §2-D 본대 2차 격발 |
| BAND_REBALANCE | §2-C #2 평시 밴드 복귀 (§4순위) |
| VIX_STORM | §3-A VIX 태풍 신규 매수 중지 (정보성) |

## 집행 원장 (P29-K1) — `EXECUTION_LEDGER`
*지시↔trades 대조 — 매칭 윈도/추상 티커 (정보성)*

| 키 | 값 |
|---|---|
| match_window_bd | 5 |
| banner_max | 3 |
| abstract_tickers.방어자산 | `['EDV', 'KMLM', 'CTA', 'GDE']` |
| abstract_tickers.수익권자산 | CORE |

## 상관 판정 그룹 (P29-K2) — `CORR_GROUP`
*CORR_RULES 밴드 적용 그룹 — equity_core 는 판정 제외*

| 키 | 값 |
|---|---|
| RSSB | stacking |
| GDE | stacking |
| RSSY | stacking |
| KMLM | alternative |
| CTA | alternative |
| EDV | regime_dependent |
| QLD | equity_core |
| AVUV | equity_core |

## 인플레 분열 캡션 (P29-K3) — `INFLATION_SPLIT`
*실현/기대 서브 점수 괴리 표시 전용 — 축 v2 불변*

| 키 | 값 |
|---|---|
| divergence_min | 0.6 |

## 평시 탄약 하한 (P29-K4) — `AMMO_FLOOR`
*정보성 캡션 — 전시/기어 진행 중 침묵*

| 키 | 값 |
|---|---|
| min_pct | 0.05 |

## 집행 가능성 게이트 (Phase 35) — `EXECUTION_FEASIBILITY`
*데이터·보유·자금 출처 확인 — 관찰 전용, 자동 주문 없음*

| 키 | 값 |
|---|---|
| block_all_levels | `('blocked',)` |
| block_buy_levels | `('hold_new_buys',)` |
| cash_epsilon_usd | 1 |
| automatic_paired_sell | False |
| automatic_new_deposit | False |

## 포트폴리오 위험헌법 (Phase 35) — `PORTFOLIO_RISK_POLICY`
*None은 사령관 미결값 — 코드가 임의 보충하지 않음*

| 키 | 값 |
|---|---|
| observation_only | True |
| max_equity_beta | None |
| max_gross_exposure | None |
| max_portfolio_mdd_pct | None |
| max_nasdaq_equivalent_pct | None |
| min_krw_emergency_months | None |
| annual_net_contribution_krw | None |
| annual_withdrawal_krw | None |

## 룰 재심사 관문 (Phase 35) — `RULE_REVIEW_POLICY`
*90관측+측정 5건 전 유지·강등·폐기 심사 금지*

| 키 | 값 |
|---|---|
| min_shadow_observations | 90 |
| min_measured_episodes | 5 |
| automatic_rule_retirement | False |

## adaptive_growth_v2 생산 정책 — `ADAPTIVE_GROWTH_POLICY`
*현재 생산 판단 권위 — 승인형 전환 실운용, 자동 주문 권한 없음*

| 키 | 값 |
|---|---|
| policy_version | adaptive_growth_v2 |
| display_name_kr | 크로노스 적응형 성장 전략 |
| long_term_direction_kr | 현재 생산 전략 구조로 승인형 단계 전환 |
| policy_revision | satellite_bucket_v2.1 |
| mode | adaptive_transition_live |
| migration_phase | M1_POLICY_TRANSITION_LIVE |
| orders_enabled | False |
| source_sha256 | C17E4B01739844B1D4BF45732C7AE3DAE19F6151CFBB2CA058A399758E0237E0 |
| permanent_core.RSSB.target | 0.1 |
| permanent_core.RSSB.soft_min | 0.08 |
| permanent_core.RSSB.soft_max | 0.12 |
| permanent_core.RSSB.hard_floor | 0.07 |
| permanent_core.RSSB.hard_cap | 0.14 |
| permanent_core.EDV.target | 0.07 |
| permanent_core.EDV.soft_min | 0.055 |
| permanent_core.EDV.soft_max | 0.085 |
| permanent_core.EDV.hard_floor | 0.05 |
| permanent_core.EDV.hard_cap | 0.1 |
| permanent_core.GDE.target | 0.08 |
| permanent_core.GDE.soft_min | 0.06 |
| permanent_core.GDE.soft_max | 0.1 |
| permanent_core.GDE.hard_floor | 0.05 |
| permanent_core.GDE.hard_cap | 0.12 |
| permanent_core.AVUV.target | 0.08 |
| permanent_core.AVUV.soft_min | 0.06 |
| permanent_core.AVUV.soft_max | 0.1 |
| permanent_core.AVUV.hard_floor | 0.05 |
| permanent_core.AVUV.hard_cap | 0.12 |
| permanent_core.KMLM.target | 0.06 |
| permanent_core.KMLM.soft_min | 0.045 |
| permanent_core.KMLM.soft_max | 0.075 |
| permanent_core.KMLM.hard_floor | 0.04 |
| permanent_core.KMLM.hard_cap | 0.09 |
| permanent_core.CTA.target | 0.05 |
| permanent_core.CTA.soft_min | 0.03 |
| permanent_core.CTA.soft_max | 0.07 |
| permanent_core.CTA.hard_floor | 0 |
| permanent_core.CTA.hard_cap | 0.08 |
| permanent_core.CTA.research_required | True |
| permanent_core.RSSY.target | 0.06 |
| permanent_core.RSSY.soft_min | 0.045 |
| permanent_core.RSSY.soft_max | 0.075 |
| permanent_core.RSSY.hard_floor | 0.04 |
| permanent_core.RSSY.hard_cap | 0.09 |
| growth_by_state.Green.QLD.target | 0.29 |
| growth_by_state.Green.QLD.soft_min | 0.25 |
| growth_by_state.Green.QLD.soft_max | 0.31 |
| growth_by_state.Green.QLD.hard_floor | 0.2 |
| growth_by_state.Green.QLD.hard_cap | 0.33 |
| growth_by_state.Green.QQQM.target | 0.11 |
| growth_by_state.Green.QQQM.soft_min | 0.08 |
| growth_by_state.Green.QQQM.soft_max | 0.14 |
| growth_by_state.Green.QQQM.hard_floor | 0.05 |
| growth_by_state.Green.QQQM.hard_cap | 0.17 |
| growth_by_state.Green.QQQM.includes_satellites | True |
| growth_by_state.Green.CASH_EQUIV.target | 0.1 |
| growth_by_state.Green.CASH_EQUIV.soft_min | 0.08 |
| growth_by_state.Green.CASH_EQUIV.soft_max | 0.12 |
| growth_by_state.Amber.QLD.target | 0.23 |
| growth_by_state.Amber.QLD.soft_min | 0.19 |
| growth_by_state.Amber.QLD.soft_max | 0.25 |
| growth_by_state.Amber.QLD.hard_floor | 0.15 |
| growth_by_state.Amber.QLD.hard_cap | 0.28 |
| growth_by_state.Amber.QQQM.target | 0.11 |
| growth_by_state.Amber.QQQM.soft_min | 0.08 |
| growth_by_state.Amber.QQQM.soft_max | 0.14 |
| growth_by_state.Amber.QQQM.hard_floor | 0.05 |
| growth_by_state.Amber.QQQM.hard_cap | 0.16 |
| growth_by_state.Amber.QQQM.includes_satellites | True |
| growth_by_state.Amber.CASH_EQUIV.target | 0.16 |
| growth_by_state.Amber.CASH_EQUIV.soft_min | 0.13 |
| growth_by_state.Amber.CASH_EQUIV.soft_max | 0.19 |
| growth_by_state.Orange.QLD.target | 0.15 |
| growth_by_state.Orange.QLD.soft_min | 0.12 |
| growth_by_state.Orange.QLD.soft_max | 0.17 |
| growth_by_state.Orange.QLD.hard_floor | 0.08 |
| growth_by_state.Orange.QLD.hard_cap | 0.2 |
| growth_by_state.Orange.QQQM.target | 0.07 |
| growth_by_state.Orange.QQQM.soft_min | 0.04 |
| growth_by_state.Orange.QQQM.soft_max | 0.1 |
| growth_by_state.Orange.QQQM.hard_floor | 0 |
| growth_by_state.Orange.QQQM.hard_cap | 0.12 |
| growth_by_state.Orange.QQQM.includes_satellites | True |
| growth_by_state.Orange.CASH_EQUIV.target | 0.28 |
| growth_by_state.Orange.CASH_EQUIV.soft_min | 0.24 |
| growth_by_state.Orange.CASH_EQUIV.soft_max | 0.32 |
| growth_by_state.Red.QLD.target | 0.1 |
| growth_by_state.Red.QLD.soft_min | 0.05 |
| growth_by_state.Red.QLD.soft_max | 0.12 |
| growth_by_state.Red.QLD.hard_floor | 0.05 |
| growth_by_state.Red.QLD.hard_cap | 0.15 |
| growth_by_state.Red.QQQM.target | 0.05 |
| growth_by_state.Red.QQQM.soft_min | 0 |
| growth_by_state.Red.QQQM.soft_max | 0.08 |
| growth_by_state.Red.QQQM.hard_floor | 0 |
| growth_by_state.Red.QQQM.hard_cap | 0.1 |
| growth_by_state.Red.QQQM.includes_satellites | True |
| growth_by_state.Red.CASH_EQUIV.target | 0.35 |
| growth_by_state.Red.CASH_EQUIV.preposition_only | True |
| dynamic_caps.bubble_qld.정상 | 0.33 |
| dynamic_caps.bubble_qld.주의 | 0.3 |
| dynamic_caps.bubble_qld.위험 | 0.27 |
| dynamic_caps.bubble_qld.거품정점 | 0.24 |
| dynamic_caps.quadrant.Reflation.KMLM | 0.09 |
| dynamic_caps.quadrant.Reflation.GDE | 0.12 |
| dynamic_caps.quadrant.Stagflation.KMLM | 0.09 |
| dynamic_caps.quadrant.Stagflation.GDE | 0.12 |
| dynamic_caps.quadrant.Deflation.EDV | 0.1 |
| dynamic_caps.inflation_group_cap | 0.19 |
| satellite.included_in_growth_bucket | True |
| satellite.default_name_cap | 0.02 |
| satellite.same_theme_cap | 0.04 |
| satellite.new_buys_by_state.Green | True |
| satellite.new_buys_by_state.Amber | True |
| satellite.new_buys_by_state.Orange | True |
| satellite.new_buys_by_state.Red | False |
| legacy_sleeve.QUAL.production_target | 0 |
| legacy_sleeve.QUAL.new_buys | False |
| tactical_overrides.cutloss_qld_caps.cutloss_1 | 0.25 |
| tactical_overrides.cutloss_qld_caps.cutloss_2 | 0.15 |
| tactical_overrides.hourglass_qld_cap | 0.1 |
| tactical_overrides.vix_move_reduce_fraction | 0.5 |
| tactical_overrides.inflation_group | `('KMLM', 'GDE')` |
| tactical_overrides.reverse_vix_max_sale_fraction_of_position | 0.15 |
| tactical_overrides.skew.contribution_cash_fraction | 0.5 |
| tactical_overrides.skew.block_qld_buys | True |
| tactical_overrides.skew.sma20_tightening | False |
| cash_equiv.components | `('SGOV', 'USD_CASH', 'KRW_CASH')` |
| cash_equiv.purpose_subaccounts | False |
| cash_equiv.settlement_is_execution_only | True |
| accumulation.Green.mode | NORMAL |
| accumulation.Green.restore | 0.7 |
| accumulation.Green.momentum | 0.3 |
| accumulation.Green.cash_equiv | 0 |
| accumulation.Green.hard_cap_restore_fraction | 1 |
| accumulation.Green.hard_cap_restore_stages | `('hard_floor', 'soft_min', 'target')` |
| accumulation.Green.crisis_override | False |
| accumulation.Green.criteria_kr | Layer 0 비활성 + Layer 1 확정 전 — 1점이면 단일 확인 관찰 |
| accumulation.Amber.mode | NORMAL |
| accumulation.Amber.restore | 0.7 |
| accumulation.Amber.momentum | 0.15 |
| accumulation.Amber.cash_equiv | 0.15 |
| accumulation.Amber.hard_cap_restore_fraction | 0.5 |
| accumulation.Amber.hard_cap_restore_stages | `('hard_floor', 'soft_min')` |
| accumulation.Amber.crisis_override | False |
| accumulation.Amber.criteria_kr | Layer 0 활성 + Layer 1 점수 0 — 조기경보 |
| accumulation.Orange.hard_floor_restore_max | 0.3 |
| accumulation.Orange.momentum | 0 |
| accumulation.Orange.cash_equiv_min | 0.7 |
| accumulation.Orange.mode | DEFENSIVE |
| accumulation.Orange.hard_cap_restore_fraction | 0.3 |
| accumulation.Orange.hard_cap_restore_stages | `('hard_floor',)` |
| accumulation.Orange.crisis_override | True |
| accumulation.Orange.criteria_kr | Layer 0 활성 + Layer 1 점수 1 — 경계 |
| accumulation.Red.mode | RED_PREPOSITION |
| accumulation.Red.restore | 0 |
| accumulation.Red.momentum | 0 |
| accumulation.Red.cash_equiv | 1 |
| accumulation.Red.hard_cap_restore_fraction | 0 |
| accumulation.Red.hard_cap_restore_stages | `()` |
| accumulation.Red.crisis_override | True |
| accumulation.Red.criteria_kr | Layer 1 점수 2 이상 또는 Layer 2 가격 훼손 — 전시 |
| accumulation.minimum_history_bd | 252 |
| accumulation.minimum_virtual_months | 12 |
| promotion_gates.target_band_replay | True |
| promotion_gates.golden_tests | True |
| promotion_gates.minimum_shadow_months | 3 |
| promotion_gates.minimum_virtual_decisions | 12 |
| promotion_gates.no_lookahead | True |
| promotion_gates.no_major_conflicts | True |
| promotion_gates.commander_approval | True |

## adaptive 실행 엔진 잠금 (Phase 49) — `ADAPTIVE_RUNTIME_POLICY`
*생산 판단 ON, canonical 승인형 계산 ON, 자동 주문 OFF, legacy 폴백 금지*

| 키 | 값 |
|---|---|
| shadow_engine_enabled | True |
| production_transition_enabled | True |
| manual_gated_execution_enabled | True |
| live_execution_enabled | False |
| planner_version | adaptive_shadow_v2 |
| legacy_fallback_when_selected | False |
| factor_rotation_enabled | False |
| deep_buy.scout_ticker | QQQM |
| deep_buy.main_ticker | QLD |
| deep_buy.scout_fraction | 0.4 |
| deep_buy.main1_fraction_after_sma20 | 0.3 |
| deep_buy.main2_fraction_after_sma60 | 0.3 |
| deep_buy.level3_immediate_all_in | False |
| deep_buy.engaged_wartime_caps.QLD | 0.32 |
| deep_buy.engaged_wartime_caps.QQQM | 0.2 |
| deep_buy.initial_capital_denominator_fixed | True |
| hard_cap_persistence.month_end_streak | 2 |
| hard_cap_persistence.immediate_excess_pct_points | 2 |
| hard_cap_persistence.natural_dilution_max_months | 2 |

## 전략 수치 수용 관문 (Phase 78) — `STRATEGY_ACCEPTANCE_POLICY`
*UNSET은 M1 비차단·FULLY_LIVE 차단, 코드가 임의 수치 보충 금지*

| 키 | 값 |
|---|---|
| schema_version | strategy_acceptance.v1 |
| status | UNSET |
| blocks_phase | FULLY_LIVE |
| blocks_m1_transition | False |
| criteria.minimum_evaluation_years | None |
| criteria.minimum_rolling_windows | None |
| criteria.qqq_relative_cagr_floor_pct_points | None |
| criteria.minimum_mdd_improvement_pct_points | None |
| criteria.maximum_recovery_extension_months | None |
| criteria.maximum_annual_turnover_pct | None |
| requires_cost_and_tax_sensitivity | True |
| requires_out_of_sample_evidence | True |
| requires_commander_approval | True |

## CASH 원장 단일 현금 권위 (Phase 80) — `CASH_RECONCILIATION_POLICY`
*과거 브로커 참조는 감사용, 유효한 원장 USD가 사용 가능·포트폴리오 현금 권위*

| 키 | 값 |
|---|---|
| carry_forward_max_business_days | 5 |
| audit_reminder_business_days | 20 |
| ledger_tolerance_usd | 0.05 |
| ledger_adjustment_epsilon_usd | 0.005 |
| material_adjustment_usd | 10 |

## 비히클 생존 예외 (Phase 35) — `VEHICLE_SURVIVAL_POLICY`
*역할 생존·티커 교체 허용, 승인형·자동 교체 금지*

| 키 | 값 |
|---|---|
| preserve_role_not_ticker | True |
| vehicle_fail_allows_ticker_zero | True |
| replacement_requires_approval | True |
| automatic_replacement | False |

## 영구 코어 교체 관문 (Phase 60) — `CORE_REPLACEMENT_POLICY`
*역할 슬롯 보존·후보 증거·그림자·비용·사용자 승인, 자동 교체 금지*

| 키 | 값 |
|---|---|
| authority | RESEARCH_ONLY |
| automatic_replacement | False |
| role_slots.global_equity_treasury_stack | RSSB |
| role_slots.long_treasury_convexity | EDV |
| role_slots.us_equity_gold_stack | GDE |
| role_slots.us_small_value | AVUV |
| role_slots.trend_following_primary | KMLM |
| role_slots.trend_diversifier_secondary | CTA |
| role_slots.equity_futures_carry | RSSY |
| review_cadence.vehicle_health | monthly |
| review_cadence.role_fidelity | quarterly |
| review_cadence.candidate_universe | annual |
| review_cadence.structural_event | immediate |
| review_triggers.use_vehicle_monitor_aum_and_volume | True |
| review_triggers.role_fail_consecutive_quarters | 2 |
| review_triggers.expense_ratio_gap_review_bps | 35 |
| review_triggers.structural_event_immediate | True |
| review_triggers.single_period_underperformance | False |
| candidate_hard_gates.us_listed_daily_liquidity | True |
| candidate_hard_gates.role_mandate_match | True |
| candidate_hard_gates.prospectus_and_methodology_review | True |
| candidate_hard_gates.data_lineage_and_adjusted_returns | True |
| candidate_hard_gates.aum_min_musd | 100 |
| candidate_hard_gates.dollar_volume_20d_min_musd | 1 |
| candidate_hard_gates.live_history_min_days | 504 |
| candidate_hard_gates.long_evidence_preferred_days | 756 |
| candidate_hard_gates.oos_min_days | 252 |
| candidate_hard_gates.independent_role_episodes_min | 5 |
| candidate_hard_gates.live_stress_episode_min | 1 |
| candidate_hard_gates.tax_cost_liquidity_complete | True |
| decision_thresholds.candidate_score_min | 80 |
| decision_thresholds.score_advantage_min | 10 |
| decision_thresholds.major_objectives_improved_min | 2 |
| decision_thresholds.max_cagr_deterioration_pct_points | 0.5 |
| decision_thresholds.max_mdd_deterioration_pct_points | 1 |
| decision_thresholds.net_annual_advantage_min_bps | 25 |
| decision_thresholds.switching_cost_payback_max_months | 36 |
| decision_thresholds.consecutive_quarterly_passes | 2 |
| score_weights.role_fidelity | 35 |
| score_weights.portfolio_contribution | 25 |
| score_weights.vehicle_durability_operations | 20 |
| score_weights.cost_implementation | 10 |
| score_weights.evidence_governance | 10 |
| shadow_and_migration.shadow_min_observations | 126 |
| shadow_and_migration.shadow_min_quarter_ends | 2 |
| shadow_and_migration.max_role_fraction_per_review | 0.25 |
| shadow_and_migration.combined_old_new_weight_uses_role_band | True |
| shadow_and_migration.new_buys_to_incumbent_freeze_first | True |
| shadow_and_migration.user_approval_required | True |
| shadow_and_migration.emergency_role_vacancy_may_hold_cash | True |
| shadow_and_migration.post_migration_review_days | 63 |

## 단계별 코어 구조 개정 후보 — `CORE_TRANSITION_POLICY`
*달력과 독립된 검토 진행률과 최종 밴드. 생산 판단과 주문 권한이 없는 설계안*

| 키 | 값 |
|---|---|
| candidate_version | adaptive_growth_core_b1_v1 |
| base_policy_version | adaptive_growth_v2 |
| base_policy_revision | satellite_bucket_v2.1 |
| authority | PLANNING_ONLY |
| orders_enabled | False |
| stage_percentages | `(0, 25, 50, 75, 100)` |
| max_step_pct | 25 |
| reviewed_stages | `(0,)` |
| tech_solo_harvest_ticker | SCHD |
| bond_research_targets.DEFENSE_AVAILABLE.RSSB | 0.11 |
| bond_research_targets.DEFENSE_AVAILABLE.EDV | 0.09 |
| bond_research_targets.DEFENSE_AVAILABLE.KMLM | 0.06 |
| bond_research_targets.BASE_MIXED.RSSB | 0.1 |
| bond_research_targets.BASE_MIXED.EDV | 0.07 |
| bond_research_targets.BASE_MIXED.KMLM | 0.09 |
| bond_research_targets.DURATION_STRESS.RSSB | 0.09 |
| bond_research_targets.DURATION_STRESS.EDV | 0.055 |
| bond_research_targets.DURATION_STRESS.KMLM | 0.115 |
| bond_research_targets.DEFENSE_IMPAIRED.RSSB | 0.08 |
| bond_research_targets.DEFENSE_IMPAIRED.EDV | 0.05 |
| bond_research_targets.DEFENSE_IMPAIRED.KMLM | 0.13 |
| target_core.RSSB.target | 0.1 |
| target_core.RSSB.soft_min | 0.08 |
| target_core.RSSB.soft_max | 0.12 |
| target_core.RSSB.hard_floor | 0.07 |
| target_core.RSSB.hard_cap | 0.14 |
| target_core.EDV.target | 0.07 |
| target_core.EDV.soft_min | 0.055 |
| target_core.EDV.soft_max | 0.085 |
| target_core.EDV.hard_floor | 0.05 |
| target_core.EDV.hard_cap | 0.1 |
| target_core.AVUV.target | 0.08 |
| target_core.AVUV.soft_min | 0.06 |
| target_core.AVUV.soft_max | 0.1 |
| target_core.AVUV.hard_floor | 0.05 |
| target_core.AVUV.hard_cap | 0.12 |
| target_core.RSSY.target | 0.06 |
| target_core.RSSY.soft_min | 0.045 |
| target_core.RSSY.soft_max | 0.075 |
| target_core.RSSY.hard_floor | 0.04 |
| target_core.RSSY.hard_cap | 0.09 |
| target_core.KMLM.target | 0.09 |
| target_core.KMLM.soft_min | 0.07 |
| target_core.KMLM.soft_max | 0.11 |
| target_core.KMLM.hard_floor | 0.06 |
| target_core.KMLM.hard_cap | 0.13 |
| target_core.SCHD.target | 0.1 |
| target_core.SCHD.soft_min | 0.08 |
| target_core.SCHD.soft_max | 0.12 |
| target_core.SCHD.hard_floor | 0.07 |
| target_core.SCHD.hard_cap | 0.14 |

## 채권-주식 동행성 (Phase 61 연구 그림자) — `BOND_COMOVEMENT_POLICY`
*90관측 beta·완료분기 3년 평활·듀레이션 스트레스, 주문 권한 없음*

| 키 | 값 |
|---|---|
| policy_version | bond_defense_overlay_v1 |
| authority | RESEARCH_SHADOW |
| orders_enabled | False |
| stock_ticker | SPY |
| fred_series.nominal_yield | DGS10 |
| fred_series.real_yield | DFII10 |
| fred_series.inflation_expectation | T10YIE |
| history_period | 5y |
| history_limit | 1400 |
| duration_years | 10 |
| rolling_window_observations | 90 |
| minimum_window_observations | 90 |
| structural_quarters | 12 |
| minimum_structural_quarters | 6 |
| beta_defensive_max | -0.05 |
| beta_risky_min | 0.05 |
| component_risky_min | 0.02 |
| nowcast_conflict_buffer | 0.05 |
| direct_real_reconciliation_warn | 0.15 |
| duration_stress.real_yield_change_63d_caution_pp | 0.25 |
| duration_stress.real_yield_change_63d_severe_pp | 0.5 |
| duration_stress.move_caution | 105 |
| duration_stress.move_severe | 115 |
| duration_stress.tlt_1m_loss_caution_pct | -3 |
| research_targets.DEFENSE_AVAILABLE.RSSB | 0.11 |
| research_targets.DEFENSE_AVAILABLE.EDV | 0.09 |
| research_targets.DEFENSE_AVAILABLE.GDE | 0.06 |
| research_targets.DEFENSE_AVAILABLE.KMLM | 0.05 |
| research_targets.BASE_MIXED.RSSB | 0.1 |
| research_targets.BASE_MIXED.EDV | 0.07 |
| research_targets.BASE_MIXED.GDE | 0.08 |
| research_targets.BASE_MIXED.KMLM | 0.06 |
| research_targets.DURATION_STRESS.RSSB | 0.09 |
| research_targets.DURATION_STRESS.EDV | 0.055 |
| research_targets.DURATION_STRESS.GDE | 0.09 |
| research_targets.DURATION_STRESS.KMLM | 0.075 |
| research_targets.DEFENSE_IMPAIRED.RSSB | 0.08 |
| research_targets.DEFENSE_IMPAIRED.EDV | 0.05 |
| research_targets.DEFENSE_IMPAIRED.GDE | 0.1 |
| research_targets.DEFENSE_IMPAIRED.KMLM | 0.08 |
| promotion.minimum_shadow_days | 252 |
| promotion.requires_incremental_oos_win | True |
| promotion.requires_user_approval | True |
| promotion.automatic_promotion | False |

## 거래량 확인 (PHASE30-T2) — `VOLUME_CONFIRM`
*QQQ robust z 정보성 — 격발 승격은 백테 관문 후*

| 키 | 값 |
|---|---|
| window | 60 |
| min_obs | 40 |
| confirm_z | 1 |
| hollow_z | -0.5 |

## 위기 유형 CNC (PHASE31) — `CRISIS_NATURE`
*장기채 헤지 환경 — 정보성, 카드는 중복성 실측 후*

| 키 | 값 |
|---|---|
| change_window_bd | 21 |
| corr_window_bd | 63 |
| gold_decouple_corr | 0 |
| inflationary_min_lights | 2 |
| deflationary_max_lights | 0 |

## 8-Phase 레짐 타깃 (LAYER2) — `REGIME_PHASES`
*정보성 — 반기 리뷰 (§22-D)*

| 키 | 값 |
|---|---|
| early_recovery.label | ① 초기 회복 (Early Recovery) |
| early_recovery.weights.QLD | 0.25 |
| early_recovery.weights.RSSB | 0.18 |
| early_recovery.weights.EDV | 0.07 |
| early_recovery.weights.CTA | 0.1 |
| early_recovery.weights.KMLM | 0.07 |
| early_recovery.weights.RSSY | 0.08 |
| early_recovery.weights.GDE | 0.08 |
| early_recovery.weights.AVUV | 0.17 |
| early_recovery.triggers | `['ISM 제조 49→51 반등', 'INDPRO_YOY 반등', 'QQQ 200일선 상향']` |
| cruising_bull.label | ② 순항 확장 (Cruising Bull) |
| cruising_bull.weights.QLD | 0.2 |
| cruising_bull.weights.RSSB | 0.2 |
| cruising_bull.weights.EDV | 0.1 |
| cruising_bull.weights.CTA | 0.1 |
| cruising_bull.weights.KMLM | 0.1 |
| cruising_bull.weights.RSSY | 0.1 |
| cruising_bull.weights.GDE | 0.1 |
| cruising_bull.weights.AVUV | 0.1 |
| cruising_bull.triggers | `['VIX 15~20', 'HY 3~4%', '샴룰 < 0.1']` |
| overheating_warning.label | ③ 과열 경계 (Overheating Warning) |
| overheating_warning.weights.QLD | 0.2 |
| overheating_warning.weights.RSSB | 0.18 |
| overheating_warning.weights.EDV | 0.08 |
| overheating_warning.weights.CTA | 0.1 |
| overheating_warning.weights.KMLM | 0.13 |
| overheating_warning.weights.RSSY | 0.1 |
| overheating_warning.weights.GDE | 0.13 |
| overheating_warning.weights.AVUV | 0.08 |
| overheating_warning.triggers | `['AAII Bull-Bear +30% 이상', 'BofA FMS 현금 3.5% 이하']` |
| inflation_early.label | ④ 인플레 초입 (Inflation Early) |
| inflation_early.weights.QLD | 0.15 |
| inflation_early.weights.RSSB | 0.17 |
| inflation_early.weights.EDV | 0.06 |
| inflation_early.weights.CTA | 0.12 |
| inflation_early.weights.KMLM | 0.15 |
| inflation_early.weights.RSSY | 0.1 |
| inflation_early.weights.GDE | 0.15 |
| inflation_early.weights.AVUV | 0.1 |
| inflation_early.triggers | `['PPI 4% 돌파', 'WTI 1M +10~15%', 'TLT·SPY 동반 1M 마이너스']` |
| inflation_entrenched.label | ⑤ 인플레 심화 (Inflation Entrenched) |
| inflation_entrenched.weights.QLD | 0.12 |
| inflation_entrenched.weights.RSSB | 0.12 |
| inflation_entrenched.weights.EDV | 0.05 |
| inflation_entrenched.weights.CTA | 0.13 |
| inflation_entrenched.weights.KMLM | 0.2 |
| inflation_entrenched.weights.RSSY | 0.1 |
| inflation_entrenched.weights.GDE | 0.2 |
| inflation_entrenched.weights.AVUV | 0.08 |
| inflation_entrenched.triggers | `['DFII10 2.0% 돌파', 'BEI 2.7% 이상', 'MOVE 115 발동']` |
| stagflation_early.label | ⑥ 스태그 초입 (Stagflation Early) ← 2026.04 현재 |
| stagflation_early.weights.QLD | 0.15 |
| stagflation_early.weights.RSSB | 0.15 |
| stagflation_early.weights.EDV | 0.08 |
| stagflation_early.weights.CTA | 0.12 |
| stagflation_early.weights.KMLM | 0.18 |
| stagflation_early.weights.RSSY | 0.12 |
| stagflation_early.weights.GDE | 0.15 |
| stagflation_early.weights.AVUV | 0.05 |
| stagflation_early.triggers | `['WTI +15% 충격', 'ISM 제조 50~53 둔화', 'HY 3~4% 안정']` |
| stagflation_deep.label | ⑦ 스태그 심화 (Stagflation Deep) |
| stagflation_deep.weights.QLD | 0.1 |
| stagflation_deep.weights.RSSB | 0.1 |
| stagflation_deep.weights.EDV | 0.08 |
| stagflation_deep.weights.CTA | 0.15 |
| stagflation_deep.weights.KMLM | 0.2 |
| stagflation_deep.weights.RSSY | 0.12 |
| stagflation_deep.weights.GDE | 0.18 |
| stagflation_deep.weights.AVUV | 0.07 |
| stagflation_deep.triggers | `['ICSA 280K 이상', 'HY 4.0% 이상', 'ISM 47 이하']` |
| recession.label | ⑧ 침체 확정 (Deflation/Recession) |
| recession.weights.QLD | 0.1 |
| recession.weights.RSSB | 0.12 |
| recession.weights.EDV | 0.2 |
| recession.weights.CTA | 0.15 |
| recession.weights.KMLM | 0.12 |
| recession.weights.RSSY | 0.08 |
| recession.weights.GDE | 0.12 |
| recession.weights.AVUV | 0.11 |
| recession.triggers | `['샴룰 0.5 이상', 'HY 5.0% 이상', 'INDPRO_YOY 음수 지속']` |

## 보관된 구전략 자산별 밴드·특수 캡 — `PORTFOLIO_TICKERS` (`legacy_v5`)
*역사 replay·회귀 감사 전용이며 현재 생산·주문 권한 없음. weight=과거 목표 / min·max=과거 평시 밴드 / survival=§0 절대 생존선 / 특수 캡(모래시계·인플레)은 해당 룰 활성 시 max 를 대체*

| 티커 | 목표 | min | max | 모래시계 max | 인플레 6-a | 인플레 6-b | 생존선 |
|---|---|---|---|---|---|---|---|
| QLD | 20% | 15% | 40% | 15% | — | — | 5% |
| RSSB | 20% | 16% | 25% | — | — | — | 10% |
| EDV | 10% | 7% | 14% | — | — | — | 5% |
| RSSY | 10% | 7% | 14% | 15% | — | — | 5% |
| KMLM | 10% | 7% | 14% | — | 17% | 20% | 5% |
| CTA | 10% | 7% | 14% | — | — | — | 5% |
| GDE | 10% | 7% | 14% | — | 17% | 20% | 5% |
| AVUV | 10% | 7% | 14% | — | — | — | 5% |

## §2-E 거품 Z → QLD 상한 — `ZSCORE_TIERS_B` (정식 단계 B)
*매월 1일 정식 Z 값이 QLD 실효 상한을 결정 (일별 변동 미적용 — 옵션 D). 실효 상한 = min(평시 max, 거품 캡, 모래시계 캡, 컷로스 to_pct, §4-3 축소)*

| Composite Z (미만) | 단계 | QLD 상한 |
|---|---|---|
| 0.39 | 정상 | 40% |
| 0.65 | 주의 | 38% |
| 1.26 | 위험 | 35% |
| ∞ | 거품정점 | 30% |

## 스칼라 상수

| 상수 | 값 |
|---|---|
| QQQ_SMA_PERIOD | 20 |
| QQQ_CONSEC_REQUIRED | 3 |
| VIX_CRUSH_THRESHOLD | 25 |
| GEAR_CYCLE_GRACE_DAYS | 30 |
| PRICE_STALE_MAX_BDAYS | 2 |
| DB_SYNC_GRACE_MIN | 30 |
| TAX_RATE | 0.22 |
| TAX_DEDUCTION | 2500000 |
| DIVIDEND_TAX_LIMIT_KRW | 20000000 |
| MACRO_EVENTS_FOMC | `['2026-07-29', '2026-09-16', '2026-10-28', '2026-12-09']` |
| MACRO_EVENT_CPI_DAY | 12 |
| US_MARKET_HOLIDAYS | `['2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03', '2026-05-25', '2026-06-19', '2026-07-03', '2026-09-07', '2026-11-26', '2026-12-25']` |
