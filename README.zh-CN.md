<div align="center">
  <img src="docs/logo.svg" width="88" alt="BOM Risk Radar">
  <h1>BOM Risk Radar</h1>
  <p><strong>在打板之前，找出会卡住生产的那个料。</strong></p>
  <p>离线、可解释的硬件 BOM 供应链风险扫描器。无需 API Key，无运行时依赖。</p>
  <p><a href="README.md">English</a></p>
</div>

## 它解决什么问题

很多 BOM 审查发生在周五下午的 Excel 里：看得到 EOL，却看不到库存只够 0.3 次生产、
交期 22 周、关键器件没有替代料，或者生命周期字段根本没人填。

BOM Risk Radar 把普通 CSV 导出变成一份可交付的发布前检查：

- 自动识别 JLCPCB / 立创、KiCad、通用表格的表头
- 支持 UTF-8、GB18030，以及中文表头（位号、数量、型号、库存、状态、交期等）
- 按生命周期、库存覆盖、交期、单一来源、数据缺口评分
- 生成离线 HTML 仪表盘、Markdown、JSON、增强版 CSV
- 用退出码接入 GitHub Actions / GitLab CI
- `bom-radar diff` 对比两次 BOM 版本

## 快速开始

```bash
pipx install git+https://github.com/Uid-762/bom-radar.git

# 用合成数据看效果
bom-radar demo

# 检查 100 套的投产 BOM
bom-radar analyze hardware/bom.csv --build-qty 100

# 高风险时让 CI 失败
bom-radar analyze hardware/bom.csv --build-qty 100 --fail-on high
```

从源码运行：

```bash
python -m pip install -e .
bom-radar demo
```

## 输入

只要有数量列，并有 MPN、LCSC 或描述中的一列即可。中文表头也支持。

```csv
位号,数量,型号,制造商,描述,立创料号,单价,库存,状态,交期,替代料,关键性
U1,1,ESP32-S3-WROOM-1-N8R8,Espressif,Wi-Fi 模组,C000001,4.85,640,NRND,18 weeks,ESP32-S3-WROOM-1-N8R2,high
```

运行 `bom-radar init` 生成模板。数量为 0 的行会被忽略。

## 评分逻辑

每条 BOM 行累加风险点，最高 100 分。项目等级取**最差的一条**，因为一个缺货物料
就可能让整批板子停线。

| 维度 | 例子 | 最高分 |
|---|---|---:|
| 生命周期 | EOL / 停产 / LTB、NRND、Preview | 45 |
| 库存 | 库存覆盖不足 1× / 2× / 5× 投产数量 | 32 |
| 交期 | 8+ / 16+ / 26+ 周 | 24 |
| 来源 | 关键或生命周期风险料没有替代料 | 12 |
| 数据质量 | 缺 MPN / 库存 / 生命周期 / 价格 | 12 |
| 关键性 | 手动标记为高 / 中关键性 | 8 |

| 分数 | 等级 |
|---:|---|
| 80–100 | Critical |
| 60–79 | High |
| 35–59 | Medium |
| 1–34 | Low |
| 0 | Clear |

阈值都在 `src/bom_radar/rules.py`，可以按团队规则修改，报告会解释每个扣分项。

## 输出

| 文件 | 用途 |
|---|---|
| `bom-risk.html` | 离线仪表盘，可直接打印或发给同事 |
| `bom-risk.md` | PR 评论、发布说明 |
| `bom-risk.json` | 自动化、二次开发 |
| `bom-risk.csv` | 带回 Excel 的增强 BOM |

## 边界

- 不调用实时分销商 API，不保证价格和库存准确。
- 不自动替代物料。替代料仍需工程确认。
- 低分不等于安全，数据会过期。
- 不是 PLM / ERP 的替代品。

## License

MIT，见 [LICENSE](LICENSE)。

