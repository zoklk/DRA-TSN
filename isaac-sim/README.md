> Digital Shadow(졸업논문 5.5절)의 코드로 남긴다. 2026-12 이후 유지하지 않는다.
> 씬 파일(usda)과 결과 데이터는 저장소에 없다.

# isaac-sim/ — Digital Shadow

kind 클러스터에서 돌린 노드 장애 시나리오의 상태를 Isaac Sim의 공장 씬(3셀 컨베이어 + 클러스터 오버레이)에
실시간으로 그린다. 논문 실험(E1~E6)과는 별개다.

```
experiments/kind (클러스터 2개) ── experiments/fig_regime | fig_mixed (run.sh, scenario_loop.sh)
        │ kubectl 폴
        ▼
live_serve.py ──HTTP /state──▶ exts/dratsn.live (Kit 확장) ──세션 레이어──▶ factory_three_cells_v11*.usda
```

| 파일 | 역할 |
|---|---|
| [`exts/dratsn.live/`](exts/dratsn.live/README.md) | Kit 확장. `/state`를 폴링해 오버레이와 바닥(컨베이어·제품·와이어)을 세션 레이어로 칠한다. 실행·설정·검증 절차는 그 README |
| `build_factory_scene.py` | 씬을 굽는다(Isaac Sim 컨테이너의 `./python.sh`). replay 씬과 `--live-base` 라이브 베이스 |
| `sim_model.py` | 선언된 지연 모델(lognormal)과 제품 판정. Isaac 의존성 없음. 씬 빌더와 확장이 함께 쓴다. `python3 sim_model.py`가 자체 검사 |
| `test_overlay_map.py` | 확장의 오버레이 매핑이 씬 빌더와 같은지(상수, 명명 계약) usd-core로 검사 |

씬에 그리는 클러스터 데이터의 출처는 [`../experiments/fig_regime`](../experiments/fig_regime/README.md)
(`build_feed.py`가 만드는 feed v2)와 두 `live_serve.py`다.
