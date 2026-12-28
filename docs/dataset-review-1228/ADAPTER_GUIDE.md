# Adapter 검토 및 외부 Claude 구현 순서

합의한 정책은 T/E 우선, S는 보존하고 평가 구현은 뒤로 미룬다. S의 task는 구체적 UI 조작 조건이 있는 경우, 조사 데이터는 탐색·도구 호출·페이지 해석 과정이 있는 경우만 유지한다. X는 범위 밖, 보류는 검증 대기다. 둘 다 품질 drop과 구분한다. TESX.csv는 경로 후보이며 Stage 1 결정을 덮지 않는다.

## 재현 범위

runs/1218-0900/stage2/1228-1307-s200 및 작업 트리 기준. adapter_audit.csv의 run_*는 기존 first 20 실행 중 builtin 9, config 23, auto 12개에 대한 집계다. run_B1은 한 번 이상 적용 여부다. sampled는 load_dataset_rows로 다시 읽은 앞 3행, expanded는 각 행에 rr.adapt를 적용한 step 수다. instruction/obs/target/raw_output은 값이 있는 step 수다. judge_reader_*는 전용 reader가 있으면 해당 reader, 그 외에는 rr.adapt의 필드 존재 수다. 최종 prompt, raw fallback 및 LLM 응답을 실측한 값은 아니다. builtin은 raw_output을 직접 파싱하기도 하므로 target 공란만으로 실패로 세지 않는다. hash_match는 Stage 2 로더가 반환한 행 기준이며 이미지 원본 전체 일치를 의미하지 않는다.

## P0. 평가 단위와 키

- scripts/row_rules_sim.py score_dataset에서 adapt(ds,[r]) 직후 마지막 step의 idx만 변경한다. stage2_row_scores.py score_one은 결과를 원본 i로 묶는다. magicgh/MT-Mind2Web 첫 20행의 406개 B1 결과 중 370개가 부모 행 번호와 다르고 그중 79개는 범위 밖이다. 이전 집계는 재사용하지 않는다.
- 모든 step에 source_uid와 step_uid를 부여한다. source_uid는 dataset, config, split, 상대 파일명, 파일 내 행 번호를 포함하고 step_uid에는 turn_idx와 act_idx 등 원본 내 위치를 더한다. source_row_idx와 펼친 step 순번은 분리한다. 빈 확장 결과는 명시적 보류로 남긴다. 원본별 점수가 필요하면 별도 집계하고 한 행의 감점을 다른 행에 전달하지 않는다. 구 uid를 쓰는 viewer 및 보고서는 매핑을 제공하고 schema 버전을 올린다.
- 회귀 테스트로 길이 2, 0, 3인 원본을 사용한다. 총 5개 고유 step, 빈 원본 보류 1건, 마지막 원본의 오류를 바꿔도 첫 원본 불변을 확인한다. 실데이터 첫 20행도 B1 406개, 오귀속 및 누락 0건을 확인한다.
- stage3_traj.py traj_keys/group_trajs/build_traj_request에서 split/config 경계를 포함하고 step 번호가 같다는 이유만으로 후보를 덮지 않는다. 누적 history와 독립 다중 행동을 구분한다. 여러 행일 때 일괄 st[-1:] 적용을 피한다. Rule과 Judge는 같은 step_uid로 비교하고 행 등급을 모든 step에 복제하지 않는다.

## P0. 입력과 근거

- data_loader.py에 파일 선택을 모으고 Stage 2와 3이 같은 파일 목록, config, split, adapter 설정 스냅샷을 사용한다. Stage 3 prepare에서 변경을 감지하면 해당 항목만 보류한다. 기존 generic의 hash는 추출 텍스트 기반이고 GUI는 축약 가능하므로 동일한 원본 검증 기준을 별도로 정의한다.
- go-browse-wa의 gobrowse_step을 공유 모듈로 이동한다. agentnet-success-v1은 task와 실제 출력·관찰을 복원할 수 있는지 확인한다. B3 성공 라벨만으로 A를 주지 않는다. 검증 근거 부족은 grade=null + 사유로 기록하고 정식 등급은 A/B/C/drop만 유지한다. ADAPT-ERR와 규칙 예외를 데이터 불량과 분리한다. Stage 3 raw fallback을 승인된 평가와 별도 집계한다.
- stage2_autoconfig.py의 ok는 추출 후보로만 취급한다. 화면 표식 실패만으로 N으로 보내지 않는다. target이 비어 있지 않아도 행동, 평가값, 다음 상태, 계획을 구분한다. action이 없을 때 마지막 줄을 행동 근거로 채택하지 않는다. stage2_adapters.py의 chat 변환에서 content 외 tool_calls, tool_call_id, 이미지 참조, tool 응답을 보존하고 실제 모델 출력과 후보 목록을 분리한다.
- Stage 3에서는 T의 target 역할에 맞는 질문만 적용한다. 다음 화면과 가치 점수에는 행동 정확성 Q1을 적용하지 않는다. 잘림으로 근거가 사라진 경우 재구성 또는 보류한다. 38개 데이터셋에서 episode와 step 둘 다 비어 있었지만 단일 행 완결형도 있으므로 모두 연결하지 않는다.

## P1. 경로 확대 및 승인 조건

TESX_GUIDE.md의 입력 교정과 N→T 후보 검토를 수행한다. builtin/config/auto 세 구현은 유지하되 데이터 선택, 추출, 평가를 분리한다. 기존 설정을 확장하고 포맷별 전용 파서는 필요한 경우만 추가한다. 평가용 표준 표현을 학습 문자열로 사용하지 않는다. 변경 전후 동일 표본의 행 수, step 수, 추출 실패, 보류, 적용 규칙, Judge 입력 누락 및 등급 변화를 비교한다. 표본에서 여러 shard와 포맷을 포함하고 실제 원문과 대조한 후 전체 재채점한다.
