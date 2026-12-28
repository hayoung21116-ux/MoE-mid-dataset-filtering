# MoE Mid-Training Dataset Filtering 개선 작업 — Phase 1

## 1. 프로젝트 배경

현재 Browser-use 및 GUI-agent에 특화된 범용 Agent 모델의
Mid-Training에 사용할 Open Dataset을 수집하고 필터링하는
파이프라인을 개발하고 있다.

현재 Rule-based filtering과 LLM Judge filtering의 draft 구현이
완료되어 있으며, 앞으로 두 평가를 독립적으로 수행한 후
각각 A/B/C/drop 등급을 부여하고 Cross-table 분석을 통해
최종 학습 데이터를 선정할 예정이다.

이번 작업은 데이터셋 분류 체계와 Adapter 구조를 개선하는 것이다.

## 2. 프로젝트 목표

다음 사항을 반드시 고려해서 구현해줘.

- Browser/GUI 환경을 이해하는 능력에 특화된 범용 Agent 모델
- Mid-Training에서 가장 중요한 목표는 Generality와 Diversity
- 특정 JSON, AXTree, HTML 등의 포맷에 편향되지 않도록 설계
- 이전 학습에서 JSON 형식에 과적합된 경험이 있음
- 전체 token에 loss를 적용할 가능성이 높지만 아직 확정되지 않음
- 데이터 수량이 충분하지 않으므로 Recall 중심의 필터링 추구
- A/B/C/drop 등급 체계 유지
- 평가용 표준화 과정에서 원본 학습 데이터의 표현 다양성을 훼손하지 않기
- 향후 데이터셋을 추가하기 쉽고 사람이 이해하기 쉬운 구조 유지

## 3. 참고 문서

먼저 현재 프로젝트의 코드와 기존 문서를 충분히 분석해줘.

특히 다음 파일들을 확인해줘.

- CLAUDE.md
- README.md
- docs/DECISIONS.md
- docs/dataset-kinds-draft.md
- docs/stage3-llm-judge.md
- scripts/data_loader.py
- scripts/stage2_adapters.py
- scripts/stage2_autoconfig.py
- scripts/adapters.json
- scripts/stage2_row_scores.py
- scripts/row_rules_sim.py
- scripts/gui_rules.py
- scripts/stage2_generic.py
- scripts/text_fields.py
- scripts/stage3_traj.py
- scripts/stage3_judge.py
- scripts/stage3_pick.py

추가로 전달한 dataset-review-1228 디렉터리의 문서를 참고해줘.

필수 참고:
1. TESX_GUIDE.md
2. TESX.csv
3. ADAPTER_GUIDE.md
4. adapter_audit.csv

보조 참고:
5. classification.csv
6. CLAUDE_GUIDE.md
7. README.md

최신 합의 사항은 이 프롬프트가 최우선이며,
이후 TESX_GUIDE.md와 ADAPTER_GUIDE.md를 우선한다.

분석 문서는 실제 원본 표본을 바탕으로 작성되었지만
모든 데이터셋의 전체 행을 검증한 결과는 아니다.
현재 코드와 실제 데이터를 대조하고 잘못된 가설이 있으면
근거와 함께 수정해줘.

기존 실행 결과 중 다음을 참고할 수 있다.

- runs/1218-0900/stage2/1228-1307-s200
- runs/1218-0900/stage2/1224-1234
- runs/1213-1444/stage2/1216-1731/stage3/traj-v4-1221-202930

1228-1307-s200은 이름과 달리 실제 데이터셋별 first 20행 실행이다.
기존 실행별 코드와 평가 기준의 버전 차이를 고려해줘.

## 4. 확정된 데이터셋 분류 체계

사람이 관리하는 데이터셋 유형은 다음 네 가지로 유지한다.

### T — Trajectory

환경과 행동의 관계를 학습할 수 있는 데이터

- Observation + Action
- Single-step grounding
- Multi-step trajectory
- Reasoning + Action
- Recovery trajectory
- State transition
- Reward / Value prediction

### E — Environment

Browser/GUI 환경 자체의 구조와 의미를 학습할 수 있는 데이터

- Raw HTML
- DOM
- Accessibility Tree
- Android View Hierarchy
- Screenshot captioning
- UI annotation
- HTML transformation
- 환경 정보에 근거한 QA

### S — Supplementary

Browser/GUI 관련 보조 학습 데이터

- Browser tool calling
- Web navigation planning
- Browser-specific task decomposition
- 구체적인 UI 조작 조건이 있는 Task-only 데이터
- 검색, 도구 호출, 페이지 해석 과정이 존재하는 조사 데이터

S는 현재 보존하고 T/E 평가 구현을 우선한다.
이번 Phase에서 S 전용 Rule 및 Judge를 복잡하게 구현하지 않는다.

### X — Out of scope

Browser/GUI 특화 학습 범위를 벗어나는 데이터

- 일반적인 QA
- 웹에서 수집되었지만 실제 웹 환경 이해와 관련 없는 데이터
- 단순 실행용 파일 및 환경 자산
- 일반적인 코드 생성 데이터

X는 품질 등급 drop과 구분한다.
원본 파일을 삭제하지 않는다.

유형이 확정되지 않은 데이터는 별도의 pending/review 상태로 관리한다.
평가 보류는 새로운 품질 등급으로 추가하지 않는다.

혼합 데이터셋은 필요한 경우 config, split, episode 또는 row 단위로
세분화해서 분류할 수 있어야 한다.

## 5. 구현 요청 사항

### Task 1. Dataset classification 관리

TESX.csv의 113개 데이터셋을 기준으로 분류를 검증하고
공식적인 Dataset classification 설정을 구현해줘.

- Dataset ID 기반으로 관리
- T/E/S/X 및 분류 상태 관리
- Browser/GUI 도메인과 dataset type을 독립적으로 관리
- 분류 근거 및 필요 시 예외 설정 기록
- 신규 데이터셋의 미분류 상태 지원
- 기존 Stage 1의 라이선스, contamination 등 판단 유지
- 동일한 정보를 여러 파일에 중복 관리하지 않도록 설계

TESX.csv는 초기 분류 후보로 사용하고 실제 데이터와 대조할 것.

### Task 2. Data Loader 개선

Adapter 이전에 올바른 학습용 원본 파일을 읽는지 검증해줘.

특히 다음 사례를 확인하고 수정해줘.

- webgym_task_3k
  상품 CSV 대신 subsets/r4_train/tasks.jsonl 검토

- browser-tasks
  candidates.jsonl 대신 dataset.jsonl 검토

- Rico
  단순 인덱스 config 외 screenshot 및 hierarchy config 확인

- Android-in-the-Zoo-mirror
  ZIP 내부 train episode JSON과 화면 파일 연결

- mind2web-utg-crawl-outputs
  execution_trace.jsonl 내 메타데이터와 실제 행동 구분

- 현재 미지원 데이터셋의 파일 미확보와 Adapter 미지원을 구분

Stage 2와 Stage 3에서 동일한 원본 파일, config, split,
row를 사용하도록 처리한다.

train, validation, test 데이터가 의도치 않게 혼합되지 않도록 한다.

### Task 3. Adapter 구조 개선

기존 Built-in / Config / Auto 방식을 유지하면서 개선해줘.

- Config 기반 Adapter를 기본 방식으로 사용
- 복잡한 예외에 Built-in Adapter 사용
- Auto Adapter는 설정 후보 생성에 활용
- Auto 추정 후 추출률과 의미 검증을 거쳐 정식 등록
- 검증된 Adapter는 재사용할 수 있도록 저장

다음과 같은 내부 속성을 필요한 범위에서 지원한다.

dataset_type:
- T
- E
- S
- X

target_type:
- action
- evaluation
- next_state
- transformation
- 그 외 필요한 역할

layout:
- single_step
- episode_rows
- episode_nested
- conversation
- cumulative_history

observation_type:
- html
- dom
- axtree
- view_hierarchy
- screenshot
- markdown
- natural_language
- tool_response
- mixed
- unknown

위 속성은 Adapter 내부 메타데이터이며
사람이 관리하는 평가 유형을 불필요하게 늘리지 않는다.

기존 코드와 설정을 충분히 활용하고 과도한 추상화는 피한다.

### Task 4. Multi-step 매핑 오류 수정 — 최우선

ADAPTER_GUIDE.md에 설명된 MT-Mind2Web 오류를 반드시 재현하고 수정해줘.

현재 row_rules_sim.py의 score_dataset()에서 여러 step을 펼친 후
마지막 step의 idx만 원본 행 번호로 수정하고 있다.

이 때문에 다른 원본 행에 평가 결과가 귀속되거나 누락될 수 있다.

기존 검증 결과:
- 원본 20행
- 펼쳐진 Step 406개
- B1 결과 406개
- 잘못된 원본 행 귀속 370개
- 원본 행 범위 이탈 79개

source row, episode, turn, action, step의 식별자를 명확하게 관리한다.

모든 step의 원본을 정확하게 추적할 수 있어야 한다.

Step 단위 평가와 Trajectory 단위 평가를 모두 지원하고
두 결과를 독립적으로 저장할 수 있도록 한다.

원본 row의 평가 결과가 필요하면 별도로 집계한다.

### Task 5. Adapter Validation 추가

데이터셋의 실제 품질과 Adapter의 추출 성능을 분리한다.

다음 사항을 확인할 수 있는 검증 기능을 추가해줘.

- Instruction 추출률
- Observation 추출률
- Action 추출률
- Reasoning 추출률
- Episode 복원율
- Step 연결 상태
- Target 역할의 적절성
- 이미지 및 외부 참조 연결 여부
- Parser error
- 적용 가능한 Rule의 실제 평가 범위

데이터 유형별로 필요한 필드가 다르므로
모든 필드를 무조건 필수로 요구하지 않는다.

예를 들어 E 데이터는 action이 없는 것이 정상일 수 있다.

검증 상태는 valid, partial, failed 등의 형태로 관리하되
A/B/C/drop 품질 등급과 분리한다.

일부 정보만 추출되는 경우 가능한 항목은 평가하되
핵심 근거가 부족하면 최종 A 등급을 확정하지 않는다.

Adapter 오류, Rule 실행 오류, 미지원 포맷은
데이터 품질 문제로 간주하여 자동 drop하지 않는다.

자동 추출률뿐 아니라 실제 원문과 추출 결과를
사람이 비교할 수 있도록 표본 검증 출력도 제공한다.

### Task 6. Rule과 LLM Judge의 공통 Adapter 사용

동일한 원본 데이터가 Rule과 Judge에서 서로 다르게
해석되지 않도록 공통 Adapter를 사용해줘.

특히 다음 사례를 확인한다.

- apurvaga/go-browse-wa
- gui-wm/agentnet-success-v1
- jadeleiyu/web-value-sft
- jadeleiyu/WM-webarena-sft
- MT-Mind2Web

Stage 3 전용 Reader가 필요한 경우
공통 추출 로직으로 재사용할 수 있도록 정리한다.

Judge용 context 축약과 prompt 구성은 별도로 유지한다.

Stage 2와 Stage 3이 동일한 원본과 평가 단위를
사용했는지 확인할 수 있도록 UID, 원본 hash,
Adapter 설정 및 버전 정보를 적절히 기록한다.

Agent 출력이 아닌 Reward score 또는 다음 화면의 마지막 줄을
action으로 잘못 판단하지 않도록 한다.

### Task 7. 기존 N 데이터셋 재검토

TESX.csv에 기재된 N → T 후보 14개와
미채점 → T 후보를 실제 데이터 기준으로 확인해줘.

적절한 Adapter를 구현하고 잘못된 분류는 수정한다.

특히 다음을 우선한다.

- webagentlab/webchain
- shanghong/oumi-web-agent
- neulab/agent-data-collection
- mind2web-utg-crawl-outputs
- bevaya/RICO-SCA
- Android-in-the-Zoo-mirror

williambrach/html-boilerplate-labeled는
B → E 전환 여부를 확인해줘.

판단할 수 없는 데이터는 불확실한 상태로 명시하고
임의로 제외하지 않는다.

### Task 8. 표현 다양성 보존

평가를 위한 공통 Schema와 실제 학습 데이터를 구분해줘.

Adapter가 데이터를 표준화하더라도 원본의 다음 정보가
손실되지 않도록 한다.

- Observation format
- Action format
- Reasoning format
- Tool call 및 Tool response
- 원본 message role
- 이미지 참조
- 실제 원본 데이터 위치

평가용 공통 JSON Schema가 최종 학습 데이터 포맷으로
강제되지 않도록 한다.

## 6. 이번 Phase의 작업 범위 제한

이번 작업에서는 다음 사항을 본격적으로 변경하지 않는다.

- 기존 B/G/N 규칙별 평가 철학
- 개별 Rule 감점 수치
- A/B/C/drop 점수 threshold
- LLM Judge Q1~Q5 및 P1~P4의 평가 기준
- LLM Judge 가중치
- Trajectory outcome 관련 감점 정책
- 최종 Cross-table 기반 데이터 채택 정책
- 최종 학습 데이터 혼합 비율

이 부분은 Adapter 개선 이후 별도로 논의할 예정이다.

단, Adapter 오류 해결 및 올바른 평가 대상 연결을 위한
필수적인 변경은 진행하고 변경 근거를 명시한다.

기존 실행 결과는 삭제하거나 덮어쓰지 않는다.
불필요한 전체 데이터 재평가 및 유료 LLM API 호출은 하지 않는다.

## 7. 테스트 및 검증

구현 후 가능한 범위에서 실제 테스트를 실행해줘.

1. 전체 113개 데이터셋의 분류 및 처리 경로 확인
2. 기존 Adapter 적용 데이터셋의 regression test
3. MT-Mind2Web의 multi-step 매핑 오류 재현 및 해결 검증
4. Adapter 추출 표본과 원본 비교
5. 데이터셋별 고정 seed 무작위 표본 검증
6. 가능하면 여러 shard에서 최대 30 episode 또는 행 검증
7. Stage 2와 Stage 3 준비 단계의 원본 및 Step 일치 확인
8. 미채점, Adapter 오류, 미확보, 분류 보류 사유 확인
9. 기존 결과 대비 변화 및 원인 분석

LLM API 실제 호출 없이도 Judge 입력 생성 단계까지
검증할 수 있도록 한다.

현재 환경에서 원본 데이터에 접근할 수 없는 경우에는
synthetic fixture 및 기존 실행 결과를 활용한 테스트를 작성하고
원본 환경에서 추가로 실행해야 할 명령어를 제공한다.

## 8. 작업 결과 보고

작업 완료 후 다음 내용을 정리해줘.

- 기존 구현의 문제와 원인
- 변경된 구조와 데이터 흐름
- 수정 및 추가된 파일 목록
- 데이터셋별 T/E/S/X 분류 결과
- 데이터셋별 Adapter 적용 현황
- 새로 지원하게 된 데이터셋
- Adapter Validation 결과
- 기존 실행 대비 주요 변화
- 아직 해결되지 않은 문제
- 다음 단계 Rule 및 Judge 개선 시 고려할 사항
- 재현 가능한 실행 및 검증 명령어

관련 내용을 프로젝트 docs에도 문서화해줘.

현재 구조를 충분히 분석한 후 구현 계획을 간략하게 설명하고,
별도의 확인이 필요하지 않은 부분은 코드 수정과 검증까지 진행해줘.
