---
name: jlceda-board-flow
description: 用嘉立创EDA专业版从零做一块普通电路板的完整流程：定需求、选料、画原理图、比对网络表、布局、手工走线、铺铜、丝印、仿真（电压跌落 / 铜皮压降 / 发热）、查工厂文件、换料、算 BOM 成本到下单前检查，附带踩坑清单和可直接运行的脚本。只要用户要画板子、做主板/控制板/电源板/驱动板、改原理图或 PCB、摆元件、走线、查短路断路、换断货元件、问 BOM 成本、问板子会不会发热或掉电重启、下单打样前想检查一遍，就用本技能，即使用户没说"流程"或"技能"。艺术板和板上贴图用 jlceda-art-pcb；只查 CLI 用法用 easyeda-cli；只查单个元件价格用 elec-price-hunter。
---

# 嘉立创EDA 画板全流程

来自一块真实主板（ESP32-S3，82×70 mm，4 层，175 个元件，17 个舵机）从规划到下单前的经验。脚本都在那块板上跑过。

核心想法：**每一步都用另一种独立的方法核对，不相信"软件说没问题"**。那次最危险的错误都不是规则检查发现的，而是比对网络表、看实物照片、读手册、仿真和查 Gerber 发现的。

## 阶段和停顿点

标 ⛔ 的地方必须停下来给用户看，得到明确同意再往下。用户曾因为"布局还没确认就试走线"很不满；试跑也算。

| 阶段 | 做什么 | 过关标准 |
|---|---|---|
| 1 需求 | 负载清单（每路几安、同时几路）、供电来源、插口、尺寸和安装孔、哪些以后要实测 | 电流表和引脚分配表写进规划文档 |
| 2 选料 | 立创有货、封装好焊；电平、耐压、温度上限逐个查手册 | ⛔ 关键芯片、贵的、少库存的给用户看 |
| 3 原理图 | 每个模块画虚线框和大标题；模块内直接连线，模块间只用网络标签；页名用中文 | `netlist --design` 断开 {}、短路 {} |
| 4 布局 | 先读手册的布局建议，再按信号走向分区 | `geom.py place`；⛔ 出图给用户点头 |
| 5 走线 | 大电流先走，手工逐条定路径 | `route.py check` 0 间距、0 断开，再写入 |
| 6 查板 | 规则检查 + **Gerber 查短路断路和最窄处** | `drc` 0、`gerb.py check` 都是"无" |
| 7 仿真 | 电压跌落、铜皮压降、发热 | 见 `references/simulation.md`；⛔ 要改电路先问 |
| 8 丝印 | 板子定型后统一做；先出预览图 | ⛔ 用户同意后才写入 |
| 9 下单前 | 查库存和成本、换断货料、再导一次 Gerber 查一遍 | 清单、成本表、备份齐全 |

开工前先读 `references/pitfalls.md`（按阶段列的坑，几分钟能读完）。用到接口时查 `references/eda-api.md`；布局走线前读 `references/layout-routing.md`。

## 脚本

`S=<本技能目录>/scripts`，`J=<任务目录>`（放 job.json、state/、backup/）。需要 `shapely numpy scipy matplotlib opencv-python openpyxl`。运行前 `export PYTHONUTF8=1`。

```bash
python $S/eda.py init --job $J [--session ID]      # 认工程；多个窗口时必须指定
python $S/eda.py pull --job $J [--tag 改前]          # 读回整块板（约 15 秒）
python $S/eda.py diff $J/state/改前.json $J/state/board.json   # 改了什么，逐个元件和走线比
python $S/eda.py backup --job $J                    # 每页原理图 + PCB 源码
python $S/eda.py netlist --job $J --design 设计表.json   # {"R1":{"1":"VBAT","2":"GND"}} 逐脚比对
python $S/eda.py drc --job $J
python $S/eda.py swap "C9=型号A|型号B" --job $J        # 换料；先看检查结果，用户同意后加 --apply
python $S/eda.py export --job $J --out 目录           # 原理图 PDF、元件清单
python $S/geom.py place|check|draw --job $J          # 重叠、间距和连通、四层图
python $S/route.py check|draw|put --job $J 走线.py ...  # 走线文件写法见脚本开头；put 要 --apply 才写
python $S/eda.py gerber 1 2 15 16 --job $J --out $J/gb && python $S/gerb.py check --job $J --gb $J/gb
python $S/gerb.py neck --job $J --gb $J/gb J1.2 Q1.9  # 两脚之间最窄处能过多宽
python $S/power.py dc|heat --job $J 配置.json          # 压降、发热（配置格式见脚本开头）
python $S/siwave.py --job $J dc.json                 # 可选：Ansys SIwave 复核
python $S/cost.py 元件清单.xlsx --out 成本.xlsx         # 人民币成本、断货提醒
```

`spice.py` 是 LTspice 的批处理和读波形函数，供仿真脚本 import。

验证程度：只读命令、换料的每一步、圆弧拐角、压降和发热都在真实板子上跑过并互相对上。`route.py put --apply` 和 `eda.py swap --apply` 是把当时用过的写入代码整理合并而来，**合并后还没有重新写过板**：第一次用时先备份，写完立刻 `diff` 和 `gerb.py check`。

## 动用户工程的规矩

- 用户打开的窗口（origin 是 user）只能用，不能关、不能中止。别的工程和参考板只读。
- 改之前 `backup` 加 `pull --tag`，改之后 `diff`：只允许出现你打算改的那几项，多一项就不要保存。
- 用户会自己在软件里微调。每次动手前先 `pull`，以板上的位置为准，不要拿旧脚本里的坐标覆盖。
- 两个会写工程的脚本不能同时跑。单条命令超过约 2 分钟会被切到后台，长流程串成一条后台命令。
- 只有用户明确说了才写入；同意一版不等于同意下一版。
- 换型号、改数值、删东西，都要在回复里如实说清楚；和之前说的不一样时主动指出来。

## 这位用户的固定要求

换了用户就先问，不要照搬。

- 元件全放正面，位号隐藏，电阻电容不小于 0603；宁可把板子加大。
- 走线必须手工定，不用自动布线，也不要自己写寻路程序代替。
- 正反面电源用直接画的多边形填充（直边加 45° 切角），内层多个电源用自动避让铺铜，地用铺铜；信号拐角用圆弧，半径最大 2.5 mm。
- 少打过孔优先，"相邻层一横一竖"只是大方向；参考板只学思路，不照搬。
- 3D 图不开光线追踪。背面不开铜露金。
- 说中文，用短句和大白话，先给图和结论；能省就省，不要重复解释。

## 汇报

先说结论和有没有问题，再说改了什么、没动什么、还有哪些是估算或没验证。发现问题先讲清楚后果和最省事的改法，再问要不要改。
