# Calendar Bench · 气候日历转换审阅台

[English](README.md) · [主页与实录](https://master-626.github.io/climate-calendar-bench/) · [版本下载](https://github.com/Master-626/climate-calendar-bench/releases/tag/v0.1.0)

![Calendar Bench 实际审阅界面封面](docs/media/cover.png)

360 天历模式里 **2 月 30 日** 的降水脉冲，换成公历后去了哪里？Calendar Bench 对同一份 CF 日序列分别执行「按月日」和「按年内位置」映射，让研究者逐日查证源值、删日、新增日和插补依据，并把统计差异带入可复算的方法附件。它复用 xarray，不取代 NetCDF 工具，也不预测天气。

## 从一份可手查的结果开始

示例降水是**日累计量**：2000 年在 360 天历上，每天 1 mm，仅 2 月 30 日为 101 mm。以下是随包文件的实算值，缺日保持缺测：

|序列|有效天数 / 日历天数|有效日累计|峰值及最早日期|
|---|---:|---:|---|
|原始|360 / 360|460 mm|101 mm，2 月 30 日|
|按月日 → 公历|359 / 366|359 mm|1 mm，1 月 1 日（并列取最早）|
|按年内位置 → 公历|360 / 366|460 mm|101 mm，3 月 1 日|

前者直接丢掉了脉冲，后者将它从 2 月移到 3 月。即便累计量相同，季节归属也可能改变。**有效日合计不等于完整公历年总量**。可打开[方法附件](examples/reference/methods.md)、[逐日映射](examples/reference/ledger.csv)和[年度/季节统计](examples/reference/stats.csv)核对。用于自动验收的[独立手算对照](docs/ORACLE.md)用的是另一份数据。

## 安装与操作

下载[源码包](https://github.com/Master-626/climate-calendar-bench/releases/tag/v0.1.0)并解压，在项目根目录用 Python 3.11–3.13（建议 3.12）：

```bash
python -m venv .venv
# Linux/macOS：source .venv/bin/activate
# Windows PowerShell：.\.venv\Scripts\Activate.ps1
python -m pip install .
calendar-bench studio
```

打开终端打印的本地地址（默认 http://127.0.0.1:8765）。先用 360 天历示例，查看 2000 年降水，在两个日历图之间核查 2 月 30 日和公历各月 31 日；再切换到统计、逐行映射和导出。上传自己的点位序列时，需明确选定变量及角色；切换决策后重新运行。关闭服务前先下载所需文件。界面仅监听本机回环地址；[主页](https://master-626.github.io/climate-calendar-bench/)是静态介绍，不接收观测数据。[操作实录](https://master-626.github.io/climate-calendar-bench/media/walkthrough.mp4) · [实际截图](docs/media/review.png)。

### 批量审查与复算

```bash
calendar-bench inspect --input examples/360_day.nc
calendar-bench run --input examples/360_day.nc --config examples/config.json --out runs/review
calendar-bench verify runs/review
calendar-bench summary runs/review --year 2000
calendar-bench replay --input examples/360_day.nc --frozen runs/review/frozen.json --out runs/replay
```

每次使用**新的输出目录**。每个模式成员单独运行，勿先拼接不同日历。随包提供三份 1999–2000 年的 CF 合成输入；也可用 `calendar-bench sample --calendar noleap --out fresh.nc` 重新生成。运行生成：

- `date.nc`、`year.nc`：两个目标轴上的真实数据，包括没有供体的空日。
- `ledger.csv`：逐变量、逐策略、逐日的源/目标值与日期、原因、插补供体；被删的源日单列。
- `stats.csv`：原版和两种结果的有效天数、季节/年均值、日累计量合计、最大值和最早峰值日期。
- `frozen.json`、`manifest.json`、`methods.md`：绑定输入、配置、依赖版本与输出指纹；方法附件可随论文补充材料交付。哈希校验不是数字签名。

### 明确配置，再检查已有结果

配置只包含三个字段；随包 `examples/config.json` 使用以下决策：

```json
{
  "target_calendar": "proleptic_gregorian",
  "variables": {"tas": "state", "pr": "amount"},
  "state_gap": "leave"
}
```

`inspect` 会列出可用变量及其他变量被排除的原因。`state_gap` 可选 `leave`
或 `linear`；后者只插补有同年有效双侧供体的新增状态量日期，原始缺测和日累计量
始终不填。除 studio 外，成功命令输出 JSON；输入、校验或复算失败返回退出码
**2**，错误说明写入 stderr。

```bash
calendar-bench summary examples/reference
calendar-bench summary examples/reference --year 2000
```

`summary` 先校验证据包，再读取 `ledger.csv`，不重新计算、不改写文件。
输出包含源日历、所选目标日历、年份、变量角色和
`counts[策略][变量][状态]`。状态固定为 `mapped`、`source_missing`、
`inserted`、`dropped`、`interpolated`，零值也会保留。省略 `--year` 统计全部年份；
不存在的年份会报错。Python API 为
`calendar_bench.audit.summarize(bundle_path, year=2000)`。

随包参考结果在 2000 年的 `pr` 计数为：

|策略|已映射|原始缺测|新增未填|源日被删|已插值|
|---|---:|---:|---:|---:|---:|
|`date`|359|0|7|1|0|
|`year`|360|0|6|0|0|

年份筛选对目标行使用目标日期，对源端删日使用源日期，避免漏计 2 月 30 日。
这些是逐日记录数：目标网格天数不包括 `dropped`；源天数为
`mapped + source_missing + dropped`。删日数不直接等于丢失的有效降水量，
还需检查对应值和统计表。汇总与校验无需匹配记录中的运行库版本，复算仍要求精确匹配。

### 本地检查与 CI

安装项目及开发工具后，在仓库根目录执行：

```bash
python -m ruff check .
python -m pytest -q
```

测试使用临时文件，不请求网络；直接执行 `pytest -q` 也支持从源码目录导入。
离线安装所需的本地 wheelhouse 命令见[测试/恢复/构建](docs/REPRODUCE.md)。
push 和 pull request 都运行 Ruff 与 pytest；科学验收覆盖 Ubuntu/Python 3.11、
3.13 和 Windows/Python 3.12，原有发行包、独立安装与浏览器验收保留。
发行检查需要完整仓库中原有的媒体文件，纯文本源码附件省略的媒体不应被替换。

### 适用边界

只处理显式日历、1583 年起完整连续年份的午夜日序列；变量须为一维数值。三种日历为 `360_day`、`noleap` 和 `proleptic_gregorian`，兼容现代公历别名和 `365_day`。非 360 天历之间两条策略可相同。界面接受经典 NetCDF3，命令行还支持受支持的 NetCDF4/HDF5 文件。网格、时间区间、通量换算和气候预测不在范围内。[真实数据准备指南](docs/INPUTS.md)。

角色必须手动选定：**日累计量**不插补、不重分配；**状态量**可保持缺测，或仅对同年内有有效双侧供体的新增日期做线性插值。原始缺测始终保留，边界不外推。DJF 在此指**同一标记年**的 1、2、12 月，而非跨年气象冬季。没有普遍正确的映射。

[需求背景：xclim #841](https://github.com/Ouranosinc/xclim/issues/841)讨论固定补日对季节统计的潜在影响；本项目比较 [xarray 的两种确定性映射](https://docs.xarray.dev/en/stable/generated/xarray.Dataset.convert_calendar.html)，不实现随机补日算法。[架构](docs/ARCHITECTURE.md) · [测试/恢复/构建](docs/REPRODUCE.md) · [MIT 许可](LICENSE)。开发和文档有 AI 辅助；示例数据由本项目生成，截图、实录和验收结果来自实际运行。
