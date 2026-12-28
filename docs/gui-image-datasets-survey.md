# GUI agent datasets with images: survey (2026-12-24)

Requested by 하영님 on 12/24. Until now we only collected **text** GUI / browser data (`download_datasets.py` skips
images with `IMAGE_IGNORE`). Now we also need data that comes **with screenshots**.

- Rule for this list: **no overlap** with the repos in `download_datasets.py` (`ALREADY_DOWNLOADED` and `DATASETS`).
- Metadata comes from the Hugging Face API on 12/24: license tag, gated, total repo size (`treesize`, images included).
- "no tag" means the HF card has no license tag. Check the card or paper before Stage 1.
- Nothing here has been downloaded or scored yet.
- **12/28:** sections 1 and 2 were added to `download_datasets.py` as `gui-image-traj` and `gui-image-ground` (videos stay commented out). Run with `--category gui-image`.

## 1. Trajectories (screenshot + action per step), main candidates

| Repo | Platform | What | License | Size | Notes |
|---|---|---|---|---|---|
| `OpenGVLab/GUI-Odyssey` | Android | 7.7K cross-app episodes | cc-by-4.0 | 171 GB | **Removed 12/10 because it is screenshot-only.** It is valid now. `hflqf88888/GUIOdyssey` is the same data; take one |
| `OS-Copilot/OS-Genesis-mobile-data` | Android | reverse-synthesized trajectories | MIT | 2.7 GB | We have only the web part (`OS-Genesis-web-data`) |
| `yiye2023/GUIAct` | Web + Android | GUICourse: 67K single-step, 15K multi-step | apache-2.0 | 16.5 GB | |
| `henryhe0123/PC-Agent-E` | Windows | 312 human trajectories + thought | MIT | 1.6 GB | small, high quality |
| `HanXiao1999/UI-Genie-Agent-16k` | Android | synthetic trajectories | MIT | 6.9 GB | |
| `UI-MOPD/Uni-GUI-OpenMobile` | Android | 2.6K traj, 25.9K steps, 19 open-source apps | apache-2.0 | 9.4 GB | 2026 |
| `UI-MOPD/Uni-GUI-Mobile` | Android | mobile trajectories | apache-2.0 | 6.9 GB | 2026. May be built from AndroidControl; check |
| `alibabagroup/CMGUI` | Android | 18K train trajectories | cc-by-4.0 | 175 GB | **Has a bench split: take train only** |
| `lgy0404/LearnGUI` | Android | 2.2K offline tasks | apache-2.0 | 26.5 GB | Has an online bench part: take offline train only |
| `OpenGVLab/ScaleCUA-Data` | Desktop + web + mobile | ~19K planning traj + grounding | no tag | 1.07 TB | big; take the trajectory part first |
| `nvidia/ProCUA-SFT` | Desktop | 3.1M synthetic steps from 93K traj | cc-by-4.0 | 916 GB | 2026. tar shards |
| `allenai/MolmoWeb-HumanTrajs` | Web | human web trajectories | no tag | 183 GB | 2026. We have only `molmoweb2-rl-tasks` (tasks, no actions) |
| `allenai/MolmoWeb-SyntheticTrajs` | Web | synthetic web trajectories | no tag | 284 GB | 2026 |
| `allenai/MolmoWebMix2` | Web | MolmoWeb training mix | odc-by | 197 GB | Probably contains the two above; check before taking both |
| `Bofeee5675/GUI-Net-1M` | Multi-OS | TongUI, trajectories from tutorial videos | apache-2.0 | 570 GB | |
| `xlangai/aguvis-stage2` | Web + desktop + mobile | 1.3M planning steps with reasoning | apache-2.0 | 168 GB | **Re-packs AitW, AndroidControl, Mind2Web, AMEX, AitZ, GUIAct, GUI-Odyssey.** Overlaps sources we have. Take only if we want Aguvis reasoning text |
| `osunlp/Multimodal-Mind2Web` | Web | Mind2Web + screenshots | openrail | 13.6 GB | **Same tasks as `osunlp/Mind2Web`** (we have the text version). Adds only images. Has test splits: take train only |
| `ServiceNow/VideoCUA` | Desktop | 10K tasks, 55 h expert video + action logs | MIT | 26 GB | video, not screenshots |
| `markov-ai/computer-use-large` | Desktop | screen recordings | cc-by-4.0 | 856 GB | video; check if actions exist |
| `Hcompany/trajectories` | Web | <1K agent trajectories | apache-2.0 | 2.7 GB | small |
| `experimentalmachines/MobileAgent-SFT-FullMix` | Android | SFT mix | other | 19 GB | Probably a re-pack of public sets; check sources |

## 2. Grounding / screen understanding (screenshot + instruction → element or point)

Not trajectories. Useful for "where to click". Fewer reasoning tokens.

| Repo | Platform | What | License | Size |
|---|---|---|---|---|
| `OS-Copilot/OS-Atlas-data` | all | 13M+ elements | apache-2.0 | 816 GB |
| `xlangai/aguvis-stage1` | all | 4.2M grounding samples (re-pack of many sets) | apache-2.0 | 180 GB |
| `xlangai/Jedi` | Desktop | 4M examples | apache-2.0 | 99 GB |
| `Aria-UI/Aria-UI_Data` | all | web 2.9M, mobile 1.1M, desktop 150K instructions | apache-2.0 | 174 GB |
| `ServiceNow/GroundCUA` | Desktop | 56K screenshots, 3.6M elements | MIT | 22.5 GB |
| `docling-project/DeskForge-1M` | Desktop | 1.21M observations, 160M elements | MIT | 1.14 TB |
| `AutoGUI/AutoGUI-v1-702k` | Web + mobile | 702K functionality grounding | cc-by-4.0 | 137 GB |
| `neulab/MultiUI` | Web | 7.3M samples, 1M sites | odc-by (gated auto) | 955 GB |
| `allenai/MolmoWeb-SyntheticGround` | Web | synthetic grounding | odc-by | 88 GB |
| `allenai/MolmoWebMix2-Grounding` | Web | grounding mix | odc-by | 20 GB |
| `Hcompany/DragOn` | all | drag actions, 3.5M train | apache-2.0 | 61 GB |
| `osunlp/GUI-Drag-dataset` | all | 161K drag train | apache-2.0 | 27 GB |
| `BreakpointAI/breakpoint-grounding-5m` | all | 5M grounding | cc-by-4.0 | 8.6 GB |
| `yiye2023/GUIEnv` | Web | GUICourse OCR / grounding | apache-2.0 | 22.6 GB |
| `yiye2023/GUIChat` | Web | GUICourse screen QA dialogue | apache-2.0 | 7.6 GB |
| `cckevinn/GUI-Actor-Data` | all | GUI-Actor grounding mix | no tag | 438 GB |
| `Salesforce/grounding_dataset` | all | GTA1 grounding | no tag | 35 GB |
| `mlfoundations-cua-dev/agent-grounding-data` | all | grounding mix | no tag | 460 GB |
| `showlab/ShowUI-desktop` · `showlab/ShowUI-web` | Desktop · Web | ShowUI grounding | no tag | 0.5 · 44 GB |
| `agentsea/wave-ui` · `agentsea/wave-ui-25k` | all | UI element captions | no tag | 3.4 · 10.6 GB |
| `hkust-nlp/GUIMid` | — | GUI mid-training mix (paper "GUIMid") | MIT | 44 GB |
| `GD-ML/AndroidCode` | Android | 80K screen-action pairs (world model) | MIT | 0.6 GB |

Many grounding mixes (aguvis-stage1, GUI-Actor, mlfoundations) re-pack the same sources (OS-Atlas, UGround, Rico, Widget
Captioning). Taking several of them gives near-duplicates.

## 3. Found but should not go in (Stage 1 would drop)

| Repo | Why |
|---|---|
| `xwm/WildGUI` (+ `joker-112/WildGUI_Screenshots`) | cc-by-nc-4.0 (non-commercial). 12.7M traj, 8.3 TB |
| `osunlp/UGround-V1-Data` | cc-by-nc-sa-4.0 |
| `OpenDFM/MoGUI` | cc-by-nc-sa-4.0 |
| `DatoricAI/computer-use-agent-traces-250k` | gated manual, license "other", public part has <1K rows |
| `xlangai/osworld2.0-trajectory`, `mlfoundations/gelato-osworld-agent-trajectories`, many `*osworld*` runs | Agent runs on the OSWorld eval tasks: benchmark contamination |
| ScreenSpot / ScreenSpot-v2 / ScreenSpot-Pro, OSWorld-G, UI-Vision, MMBench-GUI, Mind2Web-2, AndroidWorld eval | Eval benchmarks |
| `Voxel51/*`, `cua-lite/*`, `smolagents/android-control` | Mirrors / re-packs of sets above or ones we have |
| `runamu/MONDAY` | Only video links (0 GB in repo); no license tag |

## 4. Not new, but cheap: images of datasets we already have

`download_datasets.py` dropped all `*.png/*.jpg/*.mp4` (`IMAGE_IGNORE`). Some sets we have **already ship screenshots** on
HF. Getting them with `--with-media` adds images without a new dataset. Examples: `vyokky/GUI-360`, `xlangai/AgentNet`,
`xlangai/AgentTrek`, `Yuxiang007/AMEX`, `xwm/AITZ`, `Writer/omniact`, `OS-Copilot/OS-Genesis-web-data`,
`leosltl/Android-Control`, `leosltl/Android-in-the-Wild`, `mllmTeam/MobileViews`.
`ckg/AndroidControlParsedWithImages-20k` (41 GB) is the image twin of `ckg/AndroidControlParsed-20k`.
Some store images inside parquet / tar, so `IMAGE_IGNORE` did not drop them; check per dataset.

## 5. Open questions for 하영님

- Grounding-only data (section 2): in scope, or trajectories only?
- Video datasets (VideoCUA, computer-use-large): in scope?
- Size cap: many are 100 GB – 1 TB with images. Keep `--max-gb 20` + `--big head`, or a new cap?
- Re-packs (aguvis-stage2, Multimodal-Mind2Web): skip, or take for the extra reasoning / images?
- "no tag" licenses: who checks the cards?

## Sources

- Hugging Face API (`/api/datasets/<repo>`, `/treesize/main`), 2026-12-24
- Community list: https://github.com/Khang-9966/Computer-Browser-Phone-Use-Agent-Datasets
- WildGUI / Video2GUI: https://github.com/WeiminXiong/Video2GUI
- ProCUA-SFT: https://huggingface.co/papers/2606.17321
- CUA-Suite (VideoCUA, GroundCUA): https://arxiv.org/abs/2603.24440
- DeskForge: https://arxiv.org/pdf/2610.02320
- ScaleCUA: https://arxiv.org/pdf/2509.15221
- OpenCUA / AgentNet: https://arxiv.org/pdf/2508.09123v1
