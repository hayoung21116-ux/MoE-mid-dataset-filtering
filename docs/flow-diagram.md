# 필터 워크플로우 (2026-12-15)

Stage 1 → Stage 2 는 한 번 흐르지만, **Stage 2 ↔ Stage 3 은 여러 번 오간다.**
Stage 2 규칙은 사람이 샘플에서 본 문제로 만든 것이라, Stage 3 (LLM · 사람) 확인으로 규칙이 너무 엄격한지 · 느슨한지를 재고 고친 뒤 Stage 2 를 다시 돌린다.

## 1. 전체 흐름

```mermaid
flowchart TD
    DL["다운로드<br/>download_datasets.py"] --> S1

    subgraph S1["Stage 1 · 데이터셋 gate<br/>stage1_dataset_gates.py"]
        G["rights · benchmark · text_obs · provenance · duplicate"]
    end
    S1 -->|제외| X1["쓰지 않음"]
    S1 -->|"통과 · 보류"| S2

    subgraph S2["Stage 2 · 행 점수 (점수만, 변환 없음)<br/>stage2_row_scores.py"]
        R["규칙 R1–R13 · G1–G4 (trajectory 아니면 N1–N5)"]
        R --> CF{"케이스 확신도"}
        CF -->|"확정 치명"| DROP["drop"]
        CF -->|"의심 (휴리스틱 치명, 예: R9-f)"| REV["review<br/>가중치 0"]
        CF -->|"감점 · 0점"| ABC["A / B / C<br/>점수대로"]
    end

    S2 --> PICK

    subgraph PICK["Stage 3 후보 고르기 (데이터셋마다, episode 단위)"]
        P1["review: 전부"]
        P2["B · C: 전부 (최대 1,000)"]
        P3["drop: 케이스마다 무작위 50"]
        P4["A: 무작위 200<br/>(규칙이 놓친 불량 찾기)"]
    end

    PICK --> S3

    subgraph S3["Stage 3 · 확인<br/>stage3-llm-judge.md"]
        LLM["LLM judge<br/>(원래 라벨 · Stage 2 점수는 안 보여 줌)"]
        HUM["사람 확인<br/>(verify_samples.csv o/x · LLM 판정 일부)"]
        LLM --> HUM
    end

    S3 --> M{"규칙 성적 재기<br/>precision · A 놓친 비율"}
    M -->|"케이스 precision 80% 미만<br/>(너무 엄격)"| FIX
    M -->|"A 무작위 놓친 비율 10% 초과<br/>(너무 느슨 · 새 불량 유형)"| FIX
    FIX["규칙 고치기 (하영님 결정)<br/>임계값 · 확신도 올리고 내리기 · 새 케이스"] -->|"Stage 2 다시 (싸다)"| S2

    M -->|"기준 통과"| FIN
    S3 -->|"review 행 판정"| FIN

    subgraph FIN["최종"]
        F1["review → drop 또는 A/B/C 로 복귀"]
        F2["A 1.0 · B 0.5 가중치로 섞기"]
    end
```

## 2. 왜 여러 번 오가나

| 방향 | 무엇을 | 결과 |
|---|---|---|
| Stage 2 → 3 | 규칙에 걸린 행 (review · B · C · drop 표본) | 규칙이 **너무 엄격한지** ("버린 게 진짜 나쁜가?") |
| Stage 2 → 3 | A 무작위 | 규칙이 **너무 느슨한지** ("통과한 게 진짜 좋은가?"), **새 불량 유형** |
| Stage 3 → 2 | precision 낮은 케이스 · 놓친 유형 | 임계값 조정, 케이스 확신도 변경 (확정 ↔ 의심), 새 케이스 추가 |

- 규칙에 걸린 행만 보내면 LLM 은 규칙이 이미 의심한 것만 다시 확인한다. 규칙이 모르는 불량은 A 로 통과한다 → **A 무작위 표본이 꼭 필요하다.**
- LLM 판정도 정답이 아니다. LLM 판정 일부(수십 행)는 사람이 확인한다.

## 3. 반복 비용과 멈추는 조건

- **Stage 2 는 싸다** (CPU, 규칙만). 규칙을 고칠 때마다 전체를 다시 돌려도 된다.
- **Stage 3 은 비싸다** (LLM 호출 · 사람 시간). 매 회 **표본만** 보낸다. 같은 uid 의 이전 판정은 다시 쓴다 (`uid` · `row_sha1` 로 같은 행인지 확인).
- 멈추는 조건 (시작값, 하영님 확인 대기):
  - 치명 · 의심 케이스마다 precision ≥ 80% (`precision.md`)
  - A 무작위 표본에서 놓친 비율 ≤ 10%
  - 두 번 연속 돌려도 데이터셋 판정이 바뀌지 않음

## 4. 지금 있는 것 · 없는 것 (2026-12-15)

| 단계 | 상태 |
|---|---|
| Stage 1 | 있음. 사내에서 돌림 |
| Stage 2 점수 · 확신도 · review 등급 | 있음 (12/15 확신도 추가, R9-f 만 의심) |
| `verify_samples.csv` → `precision` (사람 확인) | 있음. 아직 사람이 채운 결과 없음 |
| N1–N5 (`stage2_generic.py`) | 문서만 있음. 코드는 저장소에 없음 |
| Stage 3 후보 고르기 · LLM judge | 설계만 (`stage3-llm-judge.md`). 코드 없음 |
| review 행 최종 판정 반영 | 없음 (Stage 3 코드와 같이) |
