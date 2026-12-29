# jlceda-board-flow

Claude Code 技能：用嘉立创EDA专业版做一块普通电路板的完整流程，从定需求、画原理图、布局、手工走线，到仿真、查工厂文件、算成本。附踩坑清单和可直接运行的脚本。

来自一块真实主板（ESP32-S3，82×70 mm，4 层，175 个元件）的经验。

## 安装

```bash
git clone https://github.com/NingZiXi/jlceda-board-flow.git ~/.claude/skills/jlceda-board-flow
pip install shapely numpy scipy matplotlib opencv-python openpyxl
```

需要：嘉立创EDA专业版桌面客户端 4.1.118 以上（在 4.1.140 上实测）。可选：LTspice（电路仿真）、Ansys SIwave（复核压降）、`elec-price-hunter` 技能（查价格）。

## 内容

| 文件 | 用途 |
|---|---|
| `SKILL.md` | 9 个阶段、过关标准、脚本命令、动工程的规矩 |
| `references/pitfalls.md` | 踩过的坑：现象、原因、做法 |
| `references/layout-routing.md` | 布局和走线规则 |
| `references/simulation.md` | 仿真做哪些、怎么建模、怎么判断 |
| `references/eda-api.md` | 编辑器接口实测笔记 |
| `scripts/eda.py` | 读板、备份、对比、网络表、规则检查、换料、导出 |
| `scripts/geom.py` `route.py` | 间距和连通检查、手工走线 |
| `scripts/gerb.py` | 直接从 Gerber 查短路、断路、最窄处 |
| `scripts/power.py` `siwave.py` `spice.py` | 压降、发热、电路仿真 |
| `scripts/cost.py` | 元件成本 |

## 验证状态

只读命令和各项计算都在真实板子上跑过。`route.py put --apply` 和 `eda.py swap --apply` 由用过的写入代码整理而来，合并后还没有重新写过板，第一次用请先备份并核对。
