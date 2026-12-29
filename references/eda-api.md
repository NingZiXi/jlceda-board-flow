# 接口实测笔记（lceda-pro 4.1.140，在线模式）

换版本后先用 `lceda-pro doc api --class-name <类> --method-name <方法>` 复核。基本用法见 easyeda-cli 技能。

## 通用
- 单位：PCB 是 mil（0.0254 mm），y 向上；**铺铜结果（PourFills）的单位是 0.254 mm**。原理图单位 10 mil。
- 层号：1 正面，2 背面，15 内层1，16 内层2，3/4 正反丝印，5/6 阻焊，11 板框，12 通孔。
- PCB 的接口只在 PCB 页激活时可用，原理图的只在原理图页激活时可用。先切页，等就绪，再停 1–2 秒。
- 把"打开、等待、激活、干活"塞进一次调用，偶尔会整个卡到超时；拆成几次小调用就没事（`Eda.open` 就是这样做的）。超时后先查实际状态再重试，动作可能已经完成。
- 返回大数据：存进 `globalThis`，每次取 200 万字符。文件对象用 FileReader 转 base64。
- 在线工程的 `waitForPersistReady` 返回 notApplicable，算成功。

## 原理图
- 放元件 `sch_SourcePrimitiveComponent.add/replace/updateAttribute`，要带 `{projectId, schematicName, pageName}`，页改名后名字也要跟着改。
- 画线 `sch_PrimitiveWire.create`（不要用 Source 的）；空脚 `sch_SourcePin.setNoConnect`；虚线框 `sch_PrimitiveRectangle.create`。
- 网络表 `sch_Netlist.getNetlist('JLCEDA')`；检查 `sch_Drc.check(true,false,true)`。
- 改页名 `dmt_Schematic.modifySchematicPageName(uuid, 名字)`。

## PCB
- 导入 `pcb_Document.importChanges(undefined, true)`；换过料的元件会换新 ID，位置和角度保留。
- 摆放 `pcb_PrimitiveComponent.modify(id,{x,y,rotation,layer})`，先改层再改坐标。
- 线 `pcb_PrimitiveLine.create(net,layer,x1,y1,x2,y2,w,lock)`；弧 `pcb_PrimitiveArc.create(net,layer,x1,y1,x2,y2,角度,w)`，逆时针为正；过孔 `pcb_PrimitiveVia.create(net,x,y,孔径,外径)`。
- 填充 `pcb_PrimitiveFill.create(layer, 复杂多边形, net, 0, 0, lock)`；多边形 `pcb_MathPolygon.createComplexPolygon([[x,y,'L',...],...])`，第一个环是外形，后面是挖空。读回来只有外圈。
- 铺铜 `pcb_PrimitivePour.create(net,layer,多边形,'solid',false,名字,优先级,线宽,lock)`，之后 `rebuildAllCopperRegions()`。
- 四层：`pcb_Layer.setTheNumberOfCopperLayers(4)`，并把规则换成多层板那套（`getRuleConfiguration` → `overwriteCurrentRuleConfiguration`）。
- 板框是第 11 层的折线；安装孔用 `pcb_PrimitivePad.create(12,…)`，不金属化。
- 隐藏位号：把 `pcb_PrimitiveAttribute` 里 Designator 的 valueVisible 设成 false。
- 图像丝印 `pcb_PrimitiveImage.create`：见 jlceda-art-pcb 技能；背面给顶视图形并把水平镜像设为 true。
- 多步写入可以包在 `beginCommandGroup / commitCommandGroup / rollbackCommandGroup` 里，出错整体撤回。

## 检查和导出
- `pcb_Drc.check(true,false,true)` 返回空数组表示没有问题；`checkDetailed` 会列出每一类的数量。
- 飞线 `pcb_Document.getRatlines({limit:200})`，total 为 0 表示软件认为全部连通。
- Gerber 一次导一层；内层文件后缀是 .G1、.G2。异形焊盘用自定义光圈（AMPolygonMacro）。
