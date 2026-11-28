# 晚灯写作工坊互评服务

带班人先冻结课内名单和各作者的指定稿次。排发员安排本轮单向互评，学员在点评台领取冻稿并按原段落提交意见，带班人按实际领稿情况结课。两端使用 Python 3.11 标准库、环回 JSON HTTP 和两份独立 SQLite 库。

## 运行与回归

平台物化工程时提供正常回归入口。

```sh
python3.11 -B check_project.py
```

具名样例在独立临时库中演示完整办理，输出实际裁决和结课结果。

```sh
python3.11 -B demo.py
```

手工运行服务时，在项目目录分别启动两端。`--db` 指定各端持久数据库。重启时沿用各自原库。

```sh
python3.11 -B -m desk.http --db desk.sqlite3 --port 8041
python3.11 -B -m dispatch.http --db dispatch.sqlite3 --desk-port 8041 --port 8040
```

真实服务启动只建所需表。样例安装由演示显式执行，按样例标识原子登记，仅执行一次。重复建表或安装保留已经录入的稿次、冻结轮次、装载记录、实交和结课件。

## 排发端 JSON 接口

以下接口均为 `POST`，请求体为 UTF-8 JSON 对象。`approved`、`pending` 和 `conflict` 是 HTTP 200 内的业务裁决。查无记录、入参错误、绑定不符、状态不允许或点评台无法读取时返回相应 4xx 或 503，正文为 `{"error":"错误码"}`。标识和正文使用非空白字符串，稿次为正整数。

| 路径 | 请求字段 | 结果 |
| --- | --- | --- |
| `/put_manuscript` | `author`, `manuscript`, `passages`，每段含 `id` 和 `text` | `revision_id`, `manuscript`, `author`, `passages`。保留正文和输入顺序。空稿、空白段落、重复标识或稿件更换作者均拒绝。 |
| `/open_round` | `round_id`, `members`, `revision_ids` | 开放轮次、名单及冻稿。名单唯一，每位作者最多冻结一份稿次。名单外作者、未知稿次、重复轮次号均拒绝。 |
| `/issue` | `round_id`, `request_id`, `kind`, `options` | `state` 和规范化的 `requested`。获准时追加 `order` 与按选项号索引的 `materials`。 |
| `/lookup` | `round_id`, `request_id` | 当前申请或原裁决。已获准原单的响应含 `outcome`，以此触发原单核验。未知号返回 `request_not_found`。 |
| `/submit_feedback` | `receipt`, `revision_id`, `passage_id`, `comment` | 登记序、原首执、稿次、原段与意见。要求首执可查，且稿次及段落属于该笔实交。每次成功调用登记一条意见。 |
| `/close_round` | `round_id`, `close_id` | 本轮固定结课件，含按实交序排列的 `deliveries`，每笔含按登记序排列的 `feedback`。 |

`kind` 可取 `online` 或 `choice`，分别提交一项或两项具名选项。每项含 `option_id`, `reviewer`, `author`，可附 `revision_id` 核对冻稿。示例申请如下。

```json
{"round_id":"R","request_id":"desk-slip","kind":"choice","options":[{"option_id":"ab","reviewer":"A","author":"B"},{"option_id":"bc","reviewer":"B","author":"C"}]}
```

同一轮中 `request_id` 即获准时的 `order_id`。原申请比较具名选项及所填全部业务字段，选项数组顺序可交换。待查保存原申请并无原单，同参续办按排发已知事实重算。可办或冲突后同参复领原结果，异参返回 `request_mismatch`。已结课的轮次不接受新签发，原终局仍可复领。

资格计算使用审阅者到作者的有向边。已受理在线关系即使尚未领取也计入。未核实的每张任选单可兑现空集或单个许可项。把各张原单的可能结局与确定边组合，再逐一加入拟签单的许可项检环。每种既有结局都可安全承诺时可办，每种既有结局都无法安全承诺时冲突。结果随既有结局变化时待查且无单。同向重复关系可在检环时合并，各原单与首执仍独立。空图无环，自审成环。

`issue` 使用本地已证实的承诺状态。排发员用原单申请号调用 `lookup` 核实交稿，再以待查申请号原参调用 `issue`。`outcome: null` 表示尚未取得可验证终局，包括台端未装载、未实交或读回失败。已核实终局持久保存。未知结局下，安全新单照常签出。

## 点评台 JSON 接口

| 路径 | 请求字段 | 结果 |
| --- | --- | --- |
| `/load` | `round_id`, `order`, `materials` | `loaded` 及原单身份。由值班员原样转交排发响应中的两份材料。按原单的轮次、选项、稿次及冻稿摘要验证，原样重投安全。 |
| `/deliver` | `round_id`, `order_id`, `option_id` | 返回实交序 `sequence`、首执 `receipt`、稿次与有序段落。只需台端已载入材料。 |
| `/order_outcome` | `round_id`, `order_id` | `unknown`、`open` 或 `delivered`。终局含原实交和 `excluded_option_ids`，供排发核对。 |
| `/receipt` | `receipt` | `delivery`，未知首执时为空。 |
| `/round_deliveries` | `round_id` | 本轮一致读取的已提交实交，按整数实交序返回。 |

点评台以整张原单为单位首次实交。同选项重投复领原稿、段落和首执。另一项迟到时返回 `choice_already_delivered`。台端可以脱离排发继续办理。两个服务绑定环回地址，由可信值班人员在本机调用。

## 课中续修工坊（studio）JSON 接口

续修工坊与排发端共用一份 SQLite 库，登记批注时经环回向点评台核验首执。字符身份以冻稿段落从零计的下标表示：续修编辑是一组有序片段，`{"origin":[起,止)}` 保留并携带原字身份，`{"insert":"文"}` 插入没有身份的新字。移动即把原字片段放到新位置；复制由一个保留片段加一段同文插入构成，故副本不继承批注；替换等于删旧字加新插入，同文也不继承。单稿内同一原下标至多出现一次，重复返回 `duplicate_origin`。

| 路径 | 请求字段 | 结果 |
| --- | --- | --- |
| `/save_followup` | `revision_id`, `edit`（含每段 `passage_id` 与 `parts`） | 后续稿号、分支号与新正文。段集须与冻稿一致，越界返回 `origin_out_of_bounds`。 |
| `/open_merge` | `left_followup_id`, `right_followup_id`, `plan` | 并稿号、定稿候选正文与 `conflicts`。同一原字在两份后续稿都存留且同时入选时列为冲突，`publishable` 为假。 |
| `/decide_merge` | `merge_id`, `decisions` | 逐项显式裁定：`continuing_branch` 指明哪份是续存，`copy_range` 指明视为新副本的输出区间。漏裁、错裁或区间不符返回 422。 |
| `/release_merge` | `merge_id` | 无冲突或已裁定后生成新稿次并发布；未裁定冲突返回 `unresolved_merge_conflict`，重复发布返回 `already_published`。 |
| `/annotate` | `receipt`, `revision_id`, `passage_id`, `start`, `end`, `comment` | 按原首执、原稿次、原段与从零计半开字符区间登记批注，重投沿用同一组原号。首执或绑定不符按 4xx 拒绝。 |
| `/followup_view` | `followup_id` | 后续稿正文与逐条批注的再锚定结果。 |
| `/merge_view` | `merge_id` | 并稿正文、冲突、裁定状态与批注再锚定结果。 |
| `/manuscript_view` | `manuscript` | 已发布定稿上的全部原批注回读，含发布后迟到的原件批注。 |

批注再锚定把每条原区间解析为若干分段：`retained` 段给出新稿输出区间与文字，原范围被移动拆开时分段列出；已删字按连续区间单列 `deleted` 段并附原文。整条状态取 `retained`（原字全在）、`partial`（部分已删）或 `missing`（全删）。发布后迟到的原件批注仍可在新稿回读，但已经生成的结课件固定不改字。

## 结课截面

首次结课在排发事务内关闭签发并从点评台读取一次已提交实交截面。取得截面后按实交首执汇编当时已登记的点评，实交无意见时也保留该笔，空截面生成空结课件。台端读取失败时本次关闭与报告一起回退。旧单可以晚于截面实交，点评仍可登记，固定结课件保留原内容。同一轮使用新结课号时关联原固定件，已用结课号跨轮返回 `close_id_mismatch`。
