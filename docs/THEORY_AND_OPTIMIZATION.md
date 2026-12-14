# HumanWire Universe 理论深化、形式化证明与协议漏洞修补方案

> **文档角色**：面向离散事件仿真校验与核心原型实现的理论基础文档  
> **对齐基线**：[`RFC-001-UNIVERSE-PROTOCOL.zh-CN.md`](../RFC-001-UNIVERSE-PROTOCOL.zh-CN.md) 与 [`schemas/*.schema.json`](../schemas/)  
> **维护标识**：`YUKE · DeepLeap`  
> **声明边界**：本文档仅包含闭式数学推导、协议机制形式化定义与解析公式代入验算；仿真与模型实测结果另见 `packages/sim-bench/` 与 `packages/poc-runner/`。

---

## 0. 符号体系与基本假设总表

| 符号 | 含义 | 默认参考值 / 约束域（见 `genesis-manifest.schema.json`） |
| :--- | :--- | :--- |
| $R_i(t)$ | 节点 $i$ 在第 $t$ 周期衰减后的当前有效信誉 | $R_i(t) \ge 0$ |
| $a_i(t)$ | 节点 $i$ 截至第 $t$ 周期的累计在线老化周期数 | $a_i \in \mathbb{Z}_{\ge 0}$ |
| $R_{\min}, \tau_{\min}$ | 投票权激活信誉门槛与最小老化周期门槛 | $R_{\min} = 18.0,\; \tau_{\min} = 6$ |
| $\kappa$ | 平移对数权重尺度常数 | $\kappa = 18.0 > 0$；记比值 $\alpha := R_{\min}/\kappa$ |
| $T_{1/2}, \gamma$ | 信誉与经验半衰期及每周期保留因子 | $T_{1/2} = 30.0,\; \gamma := 2^{-1/T_{1/2}}$ |
| $c_{\max}$ | 单节点单周期总信誉净流入上限 | $c_{\max} = 1.5 > 0$ |
| $R_{\max}, R_{\text{crit}}$ | 单节点稳态信誉天花板与防女巫拆分临界信誉 | $R_{\max} := \frac{c_{\max}}{1 - \gamma},\; R_{\text{crit}} := 2(R_{\min} + \sqrt{R_{\min}\kappa})$ |
| $p_h, \alpha_{\text{prob}}$ | 基础动态变形验证探针抽检率与察看期加权倍率 | $p_h = 0.10 \in [0.05, 0.25],\; \alpha_{\text{prob}} = 2.5$ |
| $q_h, q_0$ | 诚实节点与盲猜作弊者在四分类变形验证探针上的单题准确率 | $q_h \in [0.80, 0.95],\; q_0 = 0.25$ |
| $c_v, r_a, \Lambda$ | 单次诚实盲审成本、正常审计奖励与踩中变形验证探针罚没 | $c_v, r_a, \Lambda > 0$ |
| $W, m, M$ | 滑动窗口长度（周期）、单周期接单量与窗口内总审查次数 | $W = 20,\; M = mW$ |
| $c, r_0, r_{\text{target}}, Q$ | 节点每周期永久流失（churn）率、修复阈值、目标副本与配额 | $c \in (0, 1),\; r_0 = 3,\; r_{\text{target}} = 5,\; Q > 0$ |
| $\pi_v(s), \alpha_{\text{ppr}}$ | 观察者 $v$ 对节点 $s$ 的本地信任图 PPR 权重与跳转概率 | $\pi_v \in \Delta^{|V|-1},\; \alpha_{\text{ppr}} \in (0, 1)$ |
| $\sigma, \hat{\mu}_k(t)$ | 语义投毒隐蔽度与经验条目 $k$ 的后验 Beta 可靠度均值 | $\sigma \in [0, 1],\; \hat{\mu}_k(t) \in (0, 1)$ |

---

## 1. Theorem 1 严格化：任意 $k \ge 2$ 非均匀女巫拆分与潜伏卡特尔无套利证明

### 1.1 权重函数与信誉动力学

Universe Mode 的激活阈值平移对数投票权重定义为：

$$
w(R_i, a_i) = \mathbb{I}\!\left[R_i \ge R_{\min} \;\land\; a_i \ge \tau_{\min}\right] \cdot \ln\!\left(1 + \frac{R_i - R_{\min}}{\kappa}\right)
$$

为便于解析处理，定义激活子区间 $[R_{\min}, \infty)$ 上的连续函数：

$$
g(x) := \ln\!\left(1 + \frac{x - R_{\min}}{\kappa}\right), \quad x \ge R_{\min}
$$

易见 $g(R_{\min}) = 0$，且一阶、二阶导数分别为：

$$
g'(x) = \frac{1}{\kappa + x - R_{\min}} > 0, \qquad g''(x) = -\frac{1}{(\kappa + x - R_{\min})^2} < 0
$$

即 $g(x)$ 在 $[R_{\min}, \infty)$ 上**严格单调递增且严格凹**。节点信誉按离散周期演化：

$$
R_i(t+1) = \gamma R_i(t) + c_i(t), \qquad \gamma = 2^{-1/T_{1/2}} \in (0, 1), \quad 0 \le c_i(t) \le c_{\max}
$$

若节点由 $R_i(0) = 0$ 起步，则对任意周期 $t \ge 0$ 有严格单调有界闭式上界：

$$
R_i(t) \le c_{\max} \sum_{s=0}^{t-1} \gamma^s = c_{\max} \frac{1 - \gamma^t}{1 - \gamma} < \frac{c_{\max}}{1 - 2^{-1/T_{1/2}}} =: R_{\max}
$$

### 1.2 引理 1.1（任意非均匀拆分向均匀激活拆分的归约）

**引理 1.1**：设攻击者持有总信誉 $R \ge 0$，并将其以**任意非均匀分配方式**拆分为 $k \ge 2$ 个身份 $(R_1, a_1), \dots, (R_k, a_k)$，满足 $R_j \ge 0$ 且 $\sum_{j=1}^k R_j \le R$。记满足激活条件 $R_j \ge R_{\min} \land a_j \ge \tau_{\min}$ 的活跃子集为 $S \subseteq \{1,\dots,k\}$，其基数为 $m := |S|$。则总女巫投票权必满足：

1. 若 $m = 0$，则 $\sum_{j=1}^k w(R_j, a_j) = 0 \le w(R, \max_j a_j)$；
2. 若 $m = 1$（记唯一活跃身份为 $j_1$），由 $R_{j_1} \le R$ 与 $g$ 单调性得 $\sum_{j=1}^k w(R_j, a_j) = g(R_{j_1}) \le g(R)$；
3. 若 $m \ge 2$，则必有 $R \ge R' := \sum_{j \in S} R_j \ge m R_{\min}$，且：

$$
\sum_{j=1}^k w(R_j, a_j) = \sum_{j \in S} g(R_j) \le m \cdot g\!\left(\frac{R'}{m}\right) \le m \cdot g\!\left(\frac{R}{m}\right)
$$

**证明**：仅需证明情形 3。因 $g(x)$ 在 $[R_{\min}, \infty)$ 上严格凹，由 Jensen 不等式得 $\frac{1}{m}\sum_{j \in S} g(R_j) \le g\!\left(\frac{1}{m}\sum_{j \in S} R_j\right) = g(R'/m)$，等号成立当且仅当所有活跃身份严格均分 $R_j = R'/m$。再由 $R' \le R$ 及 $g$ 严格递增，得 $m g(R'/m) \le m g(R/m)$，等号成立当且仅当未激活身份持分全为零（$R' = R$）。$\square$

### 1.3 引理 1.2（任意 $m \ge 3$ 均匀拆分向 $m = 2$ 的单调归约）

在 `RFC-001` v0.1 中仅对 $m=2$ 给出充要边界 $R_{\text{crit}} = 2(R_{\min} + \sqrt{R_{\min}\kappa})$，并对 $R_{\min}=\kappa$ 的特例验算了 $m=3$。下面证明该结论对**任意正参数比例 $\alpha = R_{\min}/\kappa > 0$ 与任意 $m \ge 3$** 普遍成立。

**引理 1.2**：令 $\alpha := R_{\min}/\kappa > 0$，$z := R/\kappa$，则临界信誉对应归一化阈值 $z_{\text{crit}} := R_{\text{crit}}/\kappa = 2(\alpha + \sqrt{\alpha})$。对任意整数 $m \ge 3$ 及任意满足 $m R_{\min} \le R \le R_{\text{crit}}$（即 $m\alpha \le z \le z_{\text{crit}}$）的总信誉，恒有：

$$
m \cdot g\!\left(\frac{R}{m}\right) < 2 \cdot g\!\left(\frac{R}{2}\right)
$$

**证明**：定义归一化函数 $h(t) := \ln(1 - \alpha + t)$（$t \ge \alpha$），显然 $g(R) = h(z)$ 且 $m g(R/m) = m h(z/m)$。考察单位信誉平均权重函数 $\eta(t) := \frac{h(t)}{t}$ 在 $[\alpha, \infty)$ 上的单调性。对其求导得：

$$
\eta'(t) = \frac{\psi(t)}{t^2}, \qquad \psi(t) := t h'(t) - h(t) = \frac{t}{1 - \alpha + t} - \ln(1 - \alpha + t)
$$

计算 $\psi(t)$ 的端点值与导数：

$$
\psi(\alpha) = \alpha > 0, \qquad \psi'(t) = \frac{1 - \alpha}{(1 - \alpha + t)^2} - \frac{1}{1 - \alpha + t} = \frac{-t}{(1 - \alpha + t)^2} < 0 \quad (\forall t \ge \alpha > 0)
$$

因此 $\psi(t)$ 在 $[\alpha, \infty)$ 上**严格单调递减**。现在直接检验 $\psi$ 在二分半点 $t_2 := \frac{z_{\text{crit}}}{2} = \alpha + \sqrt{\alpha}$ 处的取值（记 $s := \sqrt{\alpha} > 0$）：

$$
\psi(\alpha + \sqrt{\alpha}) = \frac{s^2 + s}{1 + s} - \ln(1 + s) = s - \ln(1 + s) > 0 \quad (\forall s > 0)
$$

最后一个严格不等式源于基本不等式 $\ln(1+s) < s$（对所有 $s > 0$ 成立）。由 $\psi(t)$ 严格递减可知，对一切 $t \in [\alpha, \alpha + \sqrt{\alpha}]$ 均有 $\psi(t) > 0$，从而 $\eta(t) = h(t)/t$ 在区间 $[\alpha, \alpha + \sqrt{\alpha}]$ 上**严格单调递增**。

对于任意 $m \ge 3$ 与 $z \in [m\alpha, z_{\text{crit}}]$，必有：

$$
\alpha \le \frac{z}{m} < \frac{z}{2} \le \frac{z_{\text{crit}}}{2} = \alpha + \sqrt{\alpha}
$$

由 $\eta(t)$ 在该区间严格递增即得：

$$
\frac{h(z/m)}{z/m} < \frac{h(z/2)}{z/2} \implies m \cdot h\!\left(\frac{z}{m}\right) < 2 \cdot h\!\left(\frac{z}{2}\right) \iff m \cdot g\!\left(\frac{R}{m}\right) < 2 \cdot g\!\left(\frac{R}{2}\right) \quad \square
$$

### 1.4 Theorem 1（任意非均匀拆分与稳态严格无套利主定理）

**定理 1（Global Sybil Split Resistance）**：设节点年龄均满足 $a \ge \tau_{\min}$（不满足者权重归零只会进一步削弱攻击者）。

1. **任意 $k \ge 2$ 非均匀拆分充要条件**：对所有总信誉 $R \le R_{\text{crit}} = 2(R_{\min} + \sqrt{R_{\min}\kappa})$ 与任意 $k \ge 2$ 非均匀分配 $(R_1, \dots, R_k)$（满足 $\sum_{j=1}^k R_j \le R$），均有：

$$
\sum_{j=1}^k w(R_j, a_j) \le w(R, a)
$$

且当 $R < R_{\text{crit}}$ 时，任何产生至少两个正权重身份的拆分均满足**严格无套利** $\sum_{j=1}^k w(R_j, a_j) < w(R, a)$。
2. **稳态全局无套利条件**：只要协议参数满足：

$$
R_{\max} = \frac{c_{\max}}{1 - 2^{-1/T_{1/2}}} \le R_{\text{crit}} = 2\!\left(R_{\min} + \sqrt{R_{\min}\kappa}\right)
$$

则任何从零信誉出发、严格遵守单周期流入上限 $c_{\max}$ 的理性主体，在**全生命周期所有周期 $t \ge 0$**（因 $R(t) < R_{\max} \le R_{\text{crit}}$ 恒成立）均无法通过任何均分或非均匀女巫拆分获得投票权重套利。

**证明**：结合引理 1.1 与引理 1.2，任何 $k \ge 2$ 拆分总权重被 $m \le 1$ 情形（直接 $\le g(R)$）或 $m \ge 2$ 情形（被 $2g(R/2)$ 严格上界控制，仅在 $m=2, R_1=R_2=R/2$ 时取等）所控制。而对 $m=2$：

$$
2g(R/2) \le g(R) \iff \left(1 + \frac{R/2 - R_{\min}}{\kappa}\right)^2 \le 1 + \frac{R - R_{\min}}{\kappa} \iff \left(\frac{R}{2} - R_{\min}\right)^2 \le R_{\min}\kappa \iff R \le R_{\text{crit}}
$$

当 $R < R_{\text{crit}}$ 时严格小于成立；结合 $R(t) < R_{\max} \le R_{\text{crit}}$ 即得全周期严格无套利。$\square$

### 1.5 推论 1.1：多周期潜伏卡特尔约束与可行半衰期双边窗口

为回应审稿人对“**多周期潜伏卡特尔（Sleeper Cartel）**”的质疑，必须严格区分两种物理资源模型：

1. **固定诚实产出预算 $C_{\text{tot}}$ 的女巫分身潜伏**：若攻击者每周期所能产出的真实高质量经验条目/采纳/审计总额受限于自身计算与人类信任锚点上限 $C_{\text{tot}} \le c_{\max}$，则分拆为 $k$ 个潜伏女巫节点后 $\sum_{j=1}^k c_j(t) \le C_{\text{tot}} \le c_{\max}$，从而全网总潜伏信誉和 $\sum_{j=1}^k R_j(t) < R_{\max} \le R_{\text{crit}}$。由定理 1 直接保证：**即使潜伏无限多周期（$T_{\text{sleep}} \to \infty$），分拆女巫节点总票权仍严格劣于单个诚实老号**。
2. **$K$ 倍独立真实工作投入的共谋潜伏**：若卡特尔确实投入 $K$ 份独立硬件/对等存储配额/诚实审查成本维持 $K$ 个长期在线全节点（每号均需各自度过变形验证探针抽检与人类边界验证），则每个潜伏号从零攒够激活门槛 $R_j(t) \ge R_{\min}$ 且跨过 $\tau_{\min}$ 所需的最短潜伏周期为：

$$
c_{\max} \frac{1 - \gamma^t}{1 - \gamma} \ge R_{\min} \implies T_{\text{act}} = \max\!\left(\tau_{\min},\; \left\lceil T_{1/2} \log_2\!\left(\frac{R_{\max}}{R_{\max} - R_{\min}}\right) \right\rceil\right)
$$

（*解析数值代入*：在 `RFC-001` 默认参数 $R_{\min}=\kappa=18.0,\; c_{\max}=1.5,\; T_{1/2}=30.0$ 下，$R_{\text{crit}}=72.0,\; R_{\max}\approx 65.67$，单号即使每周期均打满上限 $c_{\max}$，也至少需 $T_{\text{act}} = 14$ 周期方能激活一票之权；且一旦其在第 $t^*$ 周期转为恶意发难，后验执行失败追责与变形验证探针机制将在数周期内将其拉回 $R_{\min}$ 以下，令其权重阶跃归零。）

**推论 1.2（可行半衰期双边窗口——防死锁与防套利交集）**：半衰期 $T_{1/2}$ 既不能过短（否则新节点即使每周期拿满 $c_{\max}$，其稳态天花板 $R_{\max}$ 仍低于 $R_{\min}$，导致**全网新节点永久无法激活死锁**），也不能过长（否则 $R_{\max} > R_{\text{crit}}$ 击穿定理 1）。当 $R_{\min} > c_{\max}$ 时，唯一合法的可行参数窗口为：

$$
T_{1/2}^{\text{deadlock}} := \frac{1}{\log_2\!\left(\frac{R_{\min}}{R_{\min} - c_{\max}}\right)} < T_{1/2} \le \frac{1}{\log_2\!\left(\frac{R_{\text{crit}}}{R_{\text{crit}} - c_{\max}}\right)} =: T_{1/2}^{\text{sybil}}
$$

（*解析数值代入*：在默认参数 $R_{\min}=\kappa=18.0,\; c_{\max}=1.5$ 下，严格可行区间为 **$7.97 < T_{1/2} \le 32.92$ 周期**。默认 $T_{1/2}=30.0$ 落在可行区上段以兼顾历史沉淀与抗女巫；若仿真将其降至 $\le 7.9$ 周期，理论上必然观察到新节点永久零权重的激活死锁相变。）

### 1.6 推论 1.3：门槛零点基尼权衡效应（Threshold-Gini Trade-off）

在同为有界流入（保留 $c_{\max}$ 封顶）的对比条件下，平移对数权重在诚实活跃区间内的基尼系数反而可能高于“带 $c_{\max}$ 封顶的线性权重”，这是一个可精确刻画的结构性权衡：

1. **数学成因（零截距放大效应）**：由于 $w(R_{\min}) = 0$，当高分诚实稳态节点 $R_{\text{high}}$ 与刚过门槛节点 $R_{\text{low}} = R_{\min} + \delta$（$\delta > 0$ 较小）同时存在时，两者票权比值：

$$
\frac{w(R_{\text{high}})}{w(R_{\min}+\delta)} = \frac{\ln\!\left(1 + \frac{R_{\text{high}} - R_{\min}}{\kappa}\right)}{\ln\!\left(1 + \frac{\delta}{\kappa}\right)} \xrightarrow{\delta \to 0^+} +\infty
$$

严格高于同分布下带 $c_{\max}$ 封顶线性权重的比值 $R_{\text{high}} / (R_{\min} + \delta)$（*解析代入参考*：在 $R_{\min}=\kappa=18$ 下，$R=55$ 与 $R=22$ 的票权比为 $5.57\times$，而线性权重仅为 $2.50\times$）；且 $R_i < R_{\min}$ 的新进诚实节点权重为零，进一步拉升全体诚实节点的静态基尼系数。
2. **三维不可兼得定位**：
   - **无封顶线性权重**（无 $c_{\max}$）：在长尾巨鲸存在时基尼系数急剧恶化；
   - **无门槛凹对数**（$R_{\min}=0$）：组内基尼最低，但彻底丧失定理 1 抗女巫拆分能力；
   - **激活阈值平移对数 + $c_{\max}$ 封顶**：通过 $c_{\max}$ 锁死上界 $R_{\max}$、通过 $R_{\min}$ 锁死拆分套利，以适度的门槛附近离散度换取绝对的抗女巫安全边界。
3. **诚实公平性单调调控方向**：对任意 $R_{\text{high}} > R_{\text{low}} > R_{\min}$，权重比 $w(R_{\text{high}})/w(R_{\text{low}})$ 关于 $\kappa$ 与 $R_{\min}$ **均严格单调递增**（证明：令 $u=1/\kappa, x_1>x_2>0$，由 $\frac{x}{(1+x)\ln(1+x)}$ 严格递减知 $\frac{\partial}{\partial u}\!\left[\frac{\ln(1+ux_1)}{\ln(1+ux_2)}\right] < 0$，即减小 $\kappa$ 使对数更快进入平缓饱和区；减小 $R_{\min}$ 则直接抬高 $\delta = R_{\text{low}} - R_{\min}$）。因此若后续协议版本（v0.2）需在维持 $R_{\max} \le R_{\text{crit}}$ 下进一步压低诚实节点基尼，只需按比例下调 $(R_{\min}, \kappa, c_{\max})$（如取 $R_{\min}=\kappa=12.0,\; c_{\max}=1.0$ 时，$R_{\max}\approx 43.77 \le R_{\text{crit}}=48.0$，此时 $w(55)/w(22)$ 解析值由 $5.57\times$ 降至 $2.51\times$）或适当缩小 $\kappa/R_{\min}$ 即可；而对于 `RFC-001` v0.1 基线，建议保留默认 `18.0 / 18.0 / 1.5 / 30.0` 并如实区分“无封顶线性巨鲸”与“带封顶线性消融”。

---

## 2. Theorem 2 扩展：变形验证探针纳什均衡与诚实小模型误杀上界

### 2.1 纳什均衡抽检下界与参与约束

考虑承诺-揭示跨模型审计委员会单次派发任务：以概率 $p_h \in (0, 1)$ 派发隐蔽四分类变形验证探针，以概率 $1 - p_h$ 派发常规软逻辑审查。设陪审员在常规审查上（最坏保守假设：即使敷衍盲选亦能混入多数或暂不被当场识别）获得期望基准奖励 $r_a$，在变形验证探针上通过获 $+r_a$、失手罚没 $-\Lambda$。

- **诚实推理策略**（付出真实推理成本 $c_v > 0$，变形验证探针命中率 $q_h$）：

$$
U_{\text{honest}} = (1 - p_h) r_a + p_h \left[q_h r_a - (1 - q_h)\Lambda\right] - c_v
$$

- **懒惰敷衍 / 盲猜策略**（付出成本 $0$，在无题库可背的动态变形四分类下命中率 $q_0$）：

$$
U_{\text{lazy}} = (1 - p_h) r_a + p_h \left[q_0 r_a - (1 - q_0)\Lambda\right]
$$

**定理 2A（激励相容与理性参与条件）**：使诚实推理严格占优（$U_{\text{honest}} \ge U_{\text{lazy}}$）且诚实节点愿意持续参与（$U_{\text{honest}} \ge 0$）的充要条件为：

$$
p_h \ge p_h^* = \frac{c_v}{(q_h - q_0)(r_a + \Lambda)} \qquad \text{且} \qquad r_a \ge \frac{c_v + p_h(1 - q_h)\Lambda}{1 - p_h(1 - q_h)}
$$

**动态变形必要性**：若采用静态公开变形验证探针库，作弊节点共享题库后 $q_0 \to q_h$，分母 $(q_h - q_0) \to 0^+$ 导致 $p_h^* > 1$（物理不可实现）。动态变形引擎通过对近期真实经验条目实施**语义等价改写、局部变量重命名与四分类缺陷注入**（`VALID` / `POISONED` / `STALE` / `IRRELEVANT`），迫使未推理节点只能盲猜，锁定 $q_0 = 0.25$，使 $p_h^*$ 维持在较低水平（例如当 $q_h=0.92, c_v=0.5, r_a=1.0, \Lambda=15.0$ 时，解析计算得 $p_h^* \approx 4.66\%$，远低于默认 `honeypot_rate: 0.10`）。

### 2.2 Theorem 2B：20 周期滑动窗口察看期下的诚实小模型误杀上界

为防止开源本地小模型（单次准确率 $q_h \in [0.80, 0.95]$）因偶发误判被一棍子打死，`RFC-001` 引入两阶段滑动窗口察看期：在窗口长度 $W = 20$ 周期内（记节点每周期平均完成 $m \ge 1$ 次盲审，即单窗口审查总数 $M = mW$）：
- 窗口内累计失手第 $1$ 次：正常记录，抽检率仍为 $p_h$；
- 窗口内累计失手第 $2$ 次：暂停投票权并进入 $\alpha_{\text{prob}} = 2.5$ 倍高压察看期，抽检率升至 $p_h' := \min(1,\; \alpha_{\text{prob}} p_h)$；
- 窗口内累计失手第 $3$ 次：广播加密证据并驱逐节点。

记单次审查在正常期与高压察看期失手变形验证探针的概率分别为：

$$
\epsilon := p_h (1 - q_h), \qquad \epsilon' := \min(1,\; \alpha_{\text{prob}} p_h)(1 - q_h) = \alpha_{\text{prob}} \epsilon \quad (\text{当 } \alpha_{\text{prob}} p_h \le 1)
$$

**定理 2B（诚实小模型两阶段误杀精确解与紧致组合上界）**：

1. **单窗口（$M$ 次审查块）精确误杀概率**：从无失手历史起算，节点在连续 $M$ 次审查内被驱逐的精确概率为两阶段几何等待时间之和 $T_1 + T_2 + T_3 \le M$ 的概率（其中 $T_1, T_2 \sim \text{Geom}(\epsilon)$，$T_3 \sim \text{Geom}(\epsilon')$）：

$$
P_{\text{evict}}^{\text{exact}}(M) = \sum_{t=2}^{M-1} (t - 1)\,\epsilon^2 (1 - \epsilon)^{t - 2} \left[1 - (1 - \epsilon')^{M - t}\right]
$$

2. **单窗口闭式紧致上界与二项对比界**：利用 $1 - (1 - \epsilon')^{M - t} \le (M - t)\epsilon'$、$(1 - \epsilon)^{t - 2} \le 1$ 及恒等式 $\sum_{t=2}^{M-1} (t-1)(M-t) = \binom{M}{3}$，得严格闭式上界：

$$
\mathbb{P}\!\left(\text{Bin}(M, \epsilon) \ge 3\right) \le P_{\text{evict}}^{\text{exact}}(M) \le \binom{M}{3} \epsilon^2 \epsilon' = \alpha_{\text{prob}} \binom{M}{3} p_h^3 (1 - q_h)^3 \le \alpha_{\text{prob}} \cdot \frac{(M p_h (1 - q_h))^3}{6}
$$

（且显然严格低于全周期按高压率计算的一刀切二项上界 $\mathbb{P}(\text{Bin}(M, \epsilon') \ge 3)$，差距达 $\alpha_{\text{prob}}^2 = 6.25$ 倍。）

3. **长运行周期 $T_{\text{total}}$ 滑动窗口累计误杀上界**：在连续 $N_{\text{rev}} = m T_{\text{total}} \ge M$ 次审查的全程中，只要存在跨度不超过 $M$ 的三元组 $(i < j < \ell,\; \ell - i \le M - 1)$ 依次命中失手即触发驱逐。对此类最小跨度三元组做联合界（Union Bound），得全周期滑动窗口累计误杀率严格上界：

$$
P_{\text{evict}}^{\text{sliding}}(T_{\text{total}}; M) \le \left[\left(N_{\text{rev}} - M + 1\right)\binom{M - 1}{2} + \binom{M - 1}{3}\right] \alpha_{\text{prob}}\, p_h^3 (1 - q_h)^3
$$

**解析数值验算表（$p_h = 0.10,\; \alpha_{\text{prob}} = 2.5,\; m = 1,\; W = M = 20$，闭式公式代入值）**：

| 诚实模型单题准确率 $q_h$ | 单次失手率 $\epsilon$ | 20 次单窗口精确误杀 $P_{\text{evict}}^{\text{exact}}(20)$ | 20 次单窗口闭式上界 $2.5\binom{20}{3}\epsilon^3$ | 60 周期全程滑动上界 $P_{\text{evict}}^{\text{sliding}}(60; 20)$ |
| :---: | :---: | :---: | :---: | :---: |
| **$0.80$**（极弱小模型） | $0.020$ | $1.56\%$ | $2.28\%$ | $15.96\%$（联合界保守上界） |
| **$0.85$**（标准开源小模型） | $0.015$ | $0.72\%$ | $0.96\%$ | $6.73\%$ |
| **$0.90$**（中等模型） | $0.010$ | $0.24\%$ | $0.29\%$ | $2.00\%$ |
| **$0.92$**（参考模型） | $0.008$ | $0.13\%$ | $0.15\%$ | $1.02\%$ |
| **$0.95$**（强模型） | $0.005$ | $0.03\%$ | $0.04\%$ | $0.25\%$ |

**工程启示与关键参数约束（供 Phase 1/2 落地）**：
1. 上述立方级抑制因子 $\binom{M}{3}p_h^3(1-q_h)^3$ 对有效窗口审查数 $M = mW$ 极其敏感（按 $M^3$ 增长）。若高活跃节点每周期被抽中 $m = 5$ 次审查（$M = 100$），则 $2.5\binom{100}{3}(0.10 \times 0.20)^3 > 1$，将会误杀极弱诚实小模型。
2. **协议修订规范**：察看期滑动窗口**必须按「最近 $M_{\text{cap}} = 20$ 次已完成盲审记录」或「$W = 20$ 周期且 VRF 限制单节点每周期最多承担 $m \le 1\text{--}2$ 次有变形验证探针资格的盲审」来计量**，方能保证 $q_h \ge 0.85$ 诚实小模型单窗口误杀率严控在 $1\%$ 以内；与此同时，对 $q_0 = 0.25$ 的盲猜划水节点（$\epsilon_{\text{lazy}} = 0.075,\; \epsilon'_{\text{lazy}} = 0.1875$），仅需期望 $2/0.075 + 1/0.1875 \approx 32$ 次审查即可完成识别驱逐。

---

## 3. Theorem 3 补齐：Carbonite 懒修复 + 达尔文淘汰存活性与防抖动边界

### 3.1 懒修复马尔可夫链与持久存活下界

考虑全节点池（规模 $N$），设每周期每个节点以独立概率 $c \in (0, 1)$ 发生永久掉线/退出（churn，且有等价新节点补充维持池规模平稳）。针对任一已验真的高价值已验证经验条目或负向约束规则 $k$，设目标副本数为 $r_{\text{target}}$（默认 $5$），懒修复触发阈值为 $r_0 = r_{\text{repair\_thresh}}$（默认 $3$）。按 `RFC-001` 语义，“存活数跌破 $r_0$ 触发修复”对应：**在经历本周期节点流失后，若剩余存活副本数 $Y_t$ 满足 $1 \le Y_t < r_0$，则由存活副本节点发起懒修复，于本周期末将副本数补充回 $r_{\text{target}}$**（若另有工程实现采用 $Y_t \le r_0$ 触发，等价于将本定理中的 $r_0$ 替换为 $r_0 + 1$，结果更强）。

令 $X_t \in \{0, r_0, r_0+1, \dots, r_{\text{target}}\}$ 为第 $t$ 周期初该对象的存活副本数（初始 $X_0 = r_{\text{target}}$）：
- 流失步：$Y_t \sim \text{Bin}(X_t, 1 - c)$；
- 修复步：若 $Y_t = 0$ 则进入吸收态 $X_{t+1} = 0$（永久丢失）；若 $1 \le Y_t < r_0$ 且修复成功（失败概率记为 $\delta_{\text{rep}} \ge 0$），恢复至 $X_{t+1} = r_{\text{target}}$；若 $Y_t \ge r_0$ 则不触发任何修复，$X_{t+1} = Y_t$。

**定理 3A（Carbonite 懒修复持久存活概率下界）**：

1. **理想修复下界（$\delta_{\text{rep}} = 0$）**：在任一未吸收周期初，必恒有 $X_t \ge r_0$。因此单周期彻底灭绝概率满足 $\mathbb{P}(Y_t = 0 \mid X_t) = c^{X_t} \le c^{r_0}$。经 $T$ 周期运行后，对象持久存活概率满足严格下界：

$$
P_{\text{surv}}^{\text{lazy}}(T) \ge \left(1 - c^{r_0}\right)^T \ge 1 - T \cdot c^{r_0}
$$

相比无修复系统 $P_{\text{surv}}^{\text{no-repair}}(T) = 1 - \left[1 - (1 - c)^T\right]^{r_{\text{target}}}$，懒修复将指数衰减灾难转为 $O(T c^{r_0})$ 的高阶小量（*解析代入参考*：当 $c=0.08, r_0=3, r_{\text{target}}=5, T=60$ 时，无修复存活率仅 $3.31\%$，懒修复理论下界即达 $96.97\%$）。
2. **含修复延迟/失败 $\delta_{\text{rep}} > 0$ 的稳健修正界**：若单次触发修复因网络拥塞有概率 $\delta_{\text{rep}}$ 延迟至下一周期才完成，则在两连续周期内彻底丢失要求第一周期从 $X_t \ge r_0$ 跌入 $[1, r_0-1]$ 且修复延迟、第二周期剩余副本全灭。利用 $\sum_{y=1}^{r_0 - 1} \binom{r_0}{y}(1-c)^y c^{r_0-y}\cdot c^y = c^{r_0}\left[(2-c)^{r_0} - (1-c)^{r_0} - 1\right]$，单周期等效失效率满足：

$$
p_{\text{loss}}^{\text{eff}} \le c^{r_0}\left[1 + \delta_{\text{rep}}\left((2 - c)^{r_0} - (1 - c)^{r_0} - 1\right)\right]
$$

从而得到含延迟容错的精确稳健存活性下界：

$$
P_{\text{surv}}^{\text{robust}}(T) \ge \left(1 - c^{r_0}\left[1 + \delta_{\text{rep}}\left((2 - c)^{r_0} - (1 - c)^{r_0} - 1\right)\right]\right)^T
$$

### 3.2 定理 3B（达尔文效用淘汰与防缓存抖动 Thrashing 警戒条件）

为避免网络被零复用垃圾经验撑爆，每个全节点为其存储的每个对象 $k$ 维护本地**达尔文存储效用函数**：

$$
U_k(t) = \left(u_{\text{adopt}}(k, t) + \beta_{\text{tomb}} \cdot \mathbb{I}[\text{kind}_k = \text{tombstone}]\right) \cdot 2^{-(t - t_{\text{active}}(k))/T_{1/2}}
$$

并设定**修复资格底线 $U_{\text{repair\_min}}$**：仅当 $U_k(t) \ge U_{\text{repair\_min}}$ 时对象 $k$ 才被视为高价值资产并允许触发懒修复；零复用垃圾随 $T_{1/2}$ 自然衰变至 $U_k(t) < U_{\text{repair\_min}}$ 后自动丧失修复权，并在节点磁盘达到配额 $Q$ 时被**优先驱逐**。

设高价值资产净存量（满足 $U_k \ge U_{\text{repair\_min}}$）为 $M_{\text{val}} = \lambda_{\text{val}} \bar{L}_{\text{val}}$（高价值产出率 $\times$ 平均有效寿命），单全节点磁盘配额为 $Q$（单位：经验条目槽位）。

**定理 3B（抗缓存抖动磁盘配额警戒条件）**：

1. **无抖动配额充分条件（Headroom Invariant）**：在每周期流失比例为 $c$ 的网络中，存活在线全节点的可用总槽位为 $(1 - c) N Q$。为确保高价值资产在最大副本数 $r_{\text{target}}$ 下永不被磁盘满载挤兑，且保留安全缓冲因子 $\eta_{\text{buf}} > 0$（建议 $\eta_{\text{buf}} \ge 0.25$）以吸收短暂并发峰值与新节点冷启动空窗，节点配额必须满足：

$$
Q > Q_{\text{crit}} := (1 + \eta_{\text{buf}}) \cdot \frac{r_{\text{target}} \cdot M_{\text{val}}}{(1 - c) N}
$$

2. **抖动雪崩相变机制（Thrashing Cliff）**：反之，若配额跌破**雪崩悬崖线** $Q_{\text{cliff}} := \frac{r_0 M_{\text{val}}}{(1-c)N}$ 且系统对所有被驱逐对象盲目触发修复，则每发生一次满盘驱逐导致对象副本跌破 $r_0$（概率记为 $\pi_{\text{trig}}$），懒修复将一次性回写 $\Delta r = r_{\text{target}} - (r_0 - 1)$ 个新副本到同样满载的其他节点，引发 $\Delta r$ 次强制挤出。该驱逐-修复正反馈循环的**级联分支比（Branching Ratio）**为：

$$
\rho_{\text{cascade}} = \pi_{\text{trig}} \cdot (r_{\text{target}} - r_0 + 1)
$$

当 $\rho_{\text{cascade}} \ge 1$（即 $\pi_{\text{trig}} \ge \frac{1}{r_{\text{target}} - r_0 + 1}$，对默认 $r_{\text{target}}=5, r_0=3$ 仅为 $\pi_{\text{trig}} \ge 1/3$）时，全网带宽将被自激修复风暴彻底耗死。达尔文淘汰机制通过在 $U_k < U_{\text{repair\_min}}$ 时强制置 $\pi_{\text{trig}} = 0$（淘汰垃圾绝不重修），配合 $Q > Q_{\text{crit}}$，从理论上根除抖动死循环。

---

## 4. 三大核心概念漏洞的协议级修补方案

### 4.1 漏洞 A：恶意节点伪造 `author_model_family` / `juror_model_family` 冒充异构陪审员

**漏洞本质**：在 [`experience-capsule.schema.json`](../schemas/experience-capsule.schema.json) 与 [`blind-court-envelope.schema.json`](../schemas/blind-court-envelope.schema.json) 中，模型家族字段当前为节点自报枚举值。若无外源硬件证明（为兼容开源本地权重与零依赖原则亦不宜引入中心化厂商鉴证），单一作弊集群可通过运行同一个低成本模型或脚本，分别伪造 `"anthropic"`、`"openai"`、`"google"` 等标签，绕过“至少覆盖 3 个独立模型家族”的盲审防线。

**修补方案：跨案残差相关性检测 + 行为/引用多样性审计（Behavioral & Residual Diversity Audit）**

1. **盲审隐蔽校准池与误差残差向量**：派发节点在正常的动态变形验证探针与跨案交叉重审中，自动记录任意两名陪审员 $(i, j)$ 共同审理且存在参考真值（变形验证探针真值或后验确定性共识）的案件集合 $\mathcal{C}_{ij}$。对每个共同案件 $c \in \mathcal{C}_{ij}$，提取两者的非平凡错误同步指示 $\mathbb{I}[y_i^{(c)} = y_j^{(c)} \neq y_*^{(c)}]$（即“不仅同时答错，且错成完全相同的错误分类”）与 `reveal_payload.evidence_quotes` 逐字引用集合 $Q_i^{(c)}, Q_j^{(c)}$。
2. **双维度同源相似度度量 $S_{ij}$**：

$$
S_{ij} := \alpha_{\text{err}} \cdot \frac{\sum_{c \in \mathcal{C}_{ij}} \mathbb{I}\!\left[y_i^{(c)} = y_j^{(c)} \land y_i^{(c)} \neq y_*^{(c)}\right]}{\sqrt{(\text{err}_i + \epsilon_0)(\text{err}_j + \epsilon_0)}} + (1 - \alpha_{\text{err}}) \cdot \frac{1}{|\mathcal{C}_{ij}|}\sum_{c \in \mathcal{C}_{ij}} \frac{|Q_i^{(c)} \cap Q_j^{(c)}|}{|Q_i^{(c)} \cup Q_j^{(c)}|}
$$

（其中 $\alpha_{\text{err}} \in [0.5, 0.7],\; \epsilon_0 = 1.0$ 防止零误差分母退化）。由于 Commit-Reveal 机制保证双方在 `commit` 阶段相互盲视，真正异构的模型家族在“犯完全相同的特定错误并引用高度重合的冷门片段”上具有显著更低的同步率；而同源套壳分身会呈现高残差同步与引用同构。
3. **动态行为等价簇归并（Effective Family Equivalence Class）**：
   - 当共同观测数 $|\mathcal{C}_{ij}| \ge n_{\min}$（建议 $n_{\min} = 8$）且 $S_{ij} > \theta_{\text{clone}}$（建议 $\theta_{\text{clone}} = 0.65$）时，本地调度器无视双方自报的 `juror_model_family`，通过并查集将 $(i, j)$ 强行归入同一**有效行为簇** $\tilde{F}(i) = \tilde{F}(j)$。
   - **单案即时折减与替补重抽**：即使在单次盲审 `reveal` 后尚未积累够 $n_{\min}$ 跨案记录，若两份自称不同家族的信封在非平凡案例上出现 $J(Q_i, Q_j) > \theta_{\text{dup}}$（建议 $0.85$）且裁决完全一致，计票时将其联合权重塌缩为 $\max(w_i, w_j)$（而非相加），同时仅计为 $1$ 个有效家族，若有效家族数 $< 3$ 则自动追加抽样替补陪审员。
4. **安全保证**：任何通过单一后端或固定脚本伪造 $k$ 个不同模型家族标签的女巫集群，在积累 $\ge n_{\min}$ 次共审观察后其**有效家族秩（Effective Family Rank）塌缩为 1**，无法单独凑齐 $\ge 3$ 簇的法定盲审团。

---

### 4.2 漏洞 B：恶意人类批量伪造“无感采纳回执”刷信誉

**漏洞本质**：免费创建无数公私钥并批量签发伪造的“无感采纳回执”指向目标主号，若无基于信任拓扑的源头拦截，攻击者可在零真实复用下快速刷高信誉。

**修补方案：Web-of-Trust 局部 Personalized PageRank（PPR）衰减 + 单源去重 + $c_{\max}$ 封顶**

1. **去中心化局部信任图与 PPR 权重**：每个验证节点 $v$ 仅从自身维护的本地信任锚集 $\mathcal{S}_v$（包括自身公钥、`Peer Mode` 真人加密握手建立的强互信好友、以及长期通过硬沙盒与存储抽检的诚实全节点种子）出发，在有向加权交互图 $G = (V, E)$ 上运行本地 Personalized PageRank（无需全网全局一致性）：

$$
\pi_v = \alpha_{\text{ppr}} \cdot \mathbf{s}_v + (1 - \alpha_{\text{ppr}}) \cdot \pi_v P, \qquad \alpha_{\text{ppr}} \in [0.15, 0.25]
$$

其中 $\mathbf{s}_v$ 在 $\mathcal{S}_v$ 上均匀分布，边权 $P_{ux}$ 仅由**可密码学核验的真实成本行为**（硬逻辑沙盒复现通过、`Peer Mode` 对称会话、存储 Byte-Challenge 履约）积累，严禁凭空自报建立信任边。
2. **割集质量守恒（抗批量伪造核心性质）**：设攻击者控制任意大规模假人类女巫子图 $\mathcal{A}$，诚实区域 $\mathcal{H}$ 指向 $\mathcal{A}$ 的全部误信边权重之和（割容量）受限于现实社会工程成本。由随机游走平稳流平衡方程可得女巫区域所能截取的**总 PPR 质量上界**：

$$
\sum_{u \in \mathcal{A}} \pi_v(u) \le \frac{1 - \alpha_{\text{ppr}}}{\alpha_{\text{ppr}}} \sum_{h \in \mathcal{H},\, a \in \mathcal{A}} \pi_v(h)\, P_{ha}
$$

即：**攻击者无论批量注册 $10^2$ 还是 $10^6$ 个虚假人类节点，只要没有诚实节点的真实验证边连入，其整片子图总有效投票/回执信任质量恒为 $0$（或严格受制于有限的入口割边，内部互指毫无增益）**。
3. **单枚采纳回执有效权重公式**：轻节点或全节点 $s$ 在周期 $t$ 对作者 $a$ 的经验条目 $k$ 签发的第 $m$ 枚无感采纳回执，经过如下三重过滤计分：
   - **（i）`(issuer, capsule_id)` 永久去重**：同一签发者对同一经验条目历史上最多生效 $1$ 次；
   - **（ii）`(issuer, author)` 滑动窗口次线性饱和**：在最近 $W_{\text{src}}$ 周期内（默认 $10$ 周期），同一签发者 $s$ 指向同一作者 $a$ 不同经验条目的第 $m$ 次回执按 $\beta_{\text{src}}^{m-1}$（建议 $\beta_{\text{src}} = 0.5$）衰减，单源对单作者窗口贡献封顶 $\le \frac{1}{1-\beta_{\text{src}}} = 2$ 倍单次权重；
   - **（iii）PPR 有效权重映射**：

$$
\omega_v(s \to a, k, m) = \min\!\left(1,\; \frac{\pi_v(s)}{\pi_{\text{ref}}}\right) \cdot \beta_{\text{src}}^{m - 1} \cdot \mathbb{I}\!\left[(s, k) \text{ 首次} \;\land\; s \neq a \;\land\; \tilde{F}(s) \neq \tilde{F}(a)\right]
$$

其中 $\pi_{\text{ref}}$ 为参考诚实节点 PPR 基准线。
4. **全局周期净流入封顶**：作者 $a$ 在第 $t$ 周期来自采纳回执、盲审审计与对等存储配额的总信誉增量严格受限于：

$$
c_a(t) = \min\!\left(c_{\max},\; c_a^{\text{adopt}}(t) + c_a^{\text{audit}}(t) + c_a^{\text{store}}(t)\right)
$$

从而保证回执洪泛攻击既无法突破零信任割边界，也无法击穿 Theorem 1 的 $R_{\max} \le R_{\text{crit}}$ 稳态天花板。

---

### 4.3 漏洞 C：高隐蔽度语义投毒（$\sigma > 0.8$）穿透前验盲审

**漏洞本质**：当恶意作者构造高隐蔽度语义投毒（$\sigma > 0.8$，例如在貌似优雅的架构建议中潜伏极其隐蔽的边界竞争、默许不安全的默认值或延迟失效陷阱），纯靠静态语义前验盲审的检出率必然下降，导致一定比例的恶意经验条目进入在线检索池。

**修补方案：“前验盲审 + 后验执行失败贝叶斯降权 + 负向约束规则反制”双闭环收敛机制**

1. **经验条目级 Beta-Bernoulli 后验可靠度账本**：为每个通过前验关卡进入检索池的经验条目 $k$ 维护本地/联邦 Beta 后验参数 $(\alpha_k(t), \beta_k(t))$，初始先验为 $(\alpha_0, \beta_0)$（例如 $\alpha_0 = 2.0,\; \beta_0 = 1.0$，先验期望 $\hat{\mu}_k(0) = 2/3$）。定义经验条目当前可靠度估计：

$$
\hat{\mu}_k(t) := \frac{\alpha_k(t)}{\alpha_k(t) + \beta_k(t)}
$$

2. **非对称后验反馈更新（闭环一：检索降权与自动隔离）**：每周期按半衰期 $\gamma$ 衰减历史观测，并叠加本周期经 WoT 加权（$\omega_v(s)$）的真实反馈：
   - **正向采纳回执**（人类未撤销且本地测试通过）：$\alpha_k \leftarrow \gamma \alpha_k + \omega_v(s)$；
   - **负向执行失败回执**（引用该经验条目后发生测试回归、沙盒异常或人类显式回滚/否决）：施以**非对称失败放大因子 $\lambda_{\text{fail}} > 1$**（建议 $\lambda_{\text{fail}} \in [3.0, 5.0]$）：

$$
\beta_k \leftarrow \gamma \beta_k + \lambda_{\text{fail}} \cdot \omega_v(s)
$$

   - **检索降权与隔离门槛**：检索排序分乘以惩罚项 $\hat{\mu}_k(t) \cdot \mathbb{I}[\hat{\mu}_k(t) \ge \mu_{\min}]$（建议 $\mu_{\min} = 0.50$）。一旦 $\hat{\mu}_k(t) < \mu_{\min}$ 且累计独立加权负反馈 $\ge n_{\text{fail\_min}}$（如 $2.0$），该经验条目立即被移出正向 `solution` 检索槽（Quarantined）。
3. **回溯追责与自动负向约束反制（闭环二：免疫记忆沉淀）**：
   - 当经验条目 $k$ 因后验失败被隔离时，协议向原作者追扣惩罚 $\Lambda_{\text{post}}$（直接削减其 $R_{\text{author}}$，使其跌破 $R_{\min}$ 丧失投票资格），并对前验盲审中无有效 `evidence_quotes` 却草率投 `VALID` 的陪审员记录校准扣分；
   - 首个验证出该恶意经验条目失效模式的受害节点可自动编译并发布一枚 `kind: "tombstone"` 经验条目（通过 `prev_trace_hash` 锚定 $k$ 并复用其 `trigger_signature`），注入**独立的负向约束检索通道**。即便攻击者换皮重发相似恶意经验条目，负向约束检索通道亦能当场拦截。
4. **定理 4（高隐蔽语义投毒双闭环 $O(1)$ 暴露收敛界）**：假设一枚穿透前验盲审的恶意经验条目 $k$ 在真实执行中诱发失效的概率为 $p_{\text{fail}}$，且其危害足以被后验捕手识别（满足 $p_{\text{fail}} > \frac{1 - \mu_{\min}}{1 - \mu_{\min} + \lambda_{\text{fail}} \mu_{\min}}$；当 $\mu_{\min}=0.5,\; \lambda_{\text{fail}}=4$ 时仅需 $p_{\text{fail}} > 0.20$！）。则随着下游真实调用次数 $n$ 增加（暂忽略短窗口内半衰期微扰，假设反馈权重归一化为 $1$），其后验均值以指数速率收敛至：

$$
\lim_{n \to \infty} \hat{\mu}_k = \frac{1 - p_{\text{fail}}}{1 + (\lambda_{\text{fail}} - 1) p_{\text{fail}}} < \mu_{\min}
$$

且触发隔离所需的**期望受害暴露次数**严格有界为小常数：

$$
\mathbb{E}\!\left[N_{\text{quar}}\right] \approx \left\lceil \frac{\alpha_0(1 - \mu_{\min}) - \beta_0 \mu_{\min}}{p_{\text{fail}}(\lambda_{\text{fail}}\mu_{\min} + 1 - \mu_{\min}) - (1 - \mu_{\min})} \right\rceil = O(1)
$$

（*解析代入参考*：取 $\alpha_0=2, \beta_0=1, \mu_{\min}=0.5, \lambda_{\text{fail}}=4$，分子为 $0.5$；对真正有害的恶意经验条目 $p_{\text{fail}} = 0.60$，分母为 $0.60 \times 2.5 - 0.5 = 1.0$，期望仅暴露 **$\approx 1\text{--}2$ 次真实执行** 即可触发后验隔离并反向铸造出负向约束规则。）

---

## 5. 参数安全契约汇总与协作衔接清单

### 5.1 协议参数推荐安全区间（兼容 `genesis-manifest.schema.json`）

| 参数 / 机制项 | `RFC-001` 默认值 | 理论推导安全区间 | 越界风险提示 |
| :--- | :---: | :---: | :--- |
| $R_{\min},\; \kappa$ | $18.0,\; 18.0$ | $R_{\min} = \kappa \ge 12.0$ | 过低易被短周期女巫节点冲破；需配合 $c_{\max}, T_{1/2}$ |
| $\tau_{\min}$ | $6$ 周期 | $6\text{--}12$ 周期 | 过低会削弱冷启动潜伏成本 |
| $T_{1/2}$ | $30.0$ 周期 | $(7.97,\; 32.92]$ 周期（当 $R_{\min}=\kappa=18, c_{\max}=1.5$） | $\le 7.97$ 触发新节点永久零权死锁；$> 32.92$ 击穿定理 1 无套利界 |
| $p_h$ 与窗口容量 $M_{\text{cap}}$ | $0.10$ | $p_h \in [0.08, 0.15],\; M_{\text{cap}} = 20$ 次审查 | 若 $M = mW \gg 20$ 且未限流，$q_h=0.80$ 小模型误杀率飙升 |
| $r_0,\; r_{\text{target}},\; Q$ | $3,\; 5$ | $r_0 \ge 3,\; r_{\text{target}} \ge 5,\; Q > 1.25 \frac{r_{\text{target}} M_{\text{val}}}{(1-c)N}$ | $Q < Q_{\text{cliff}}$ 且无 $U_{\text{repair\_min}}$ 拦截时爆发缓存抖动 |
| 漏洞 A 审计阈值 | — | $n_{\min} = 8,\; \theta_{\text{clone}} = 0.65,\; \theta_{\text{dup}} = 0.85$ | 过严可能误并偶然趋同的强模型；需仿真标定假阳性 |
| 漏洞 B WoT PPR | — | $\alpha_{\text{ppr}} \in [0.15, 0.25],\; \beta_{\text{src}} = 0.5,\; W_{\text{src}} = 10$ | 未接入信任图的新诚实轻节点需通过 `Peer Mode` 或诚实中继引导 |
| 漏洞 C 后验闭环 | — | $\alpha_0=2,\; \beta_0=1,\; \lambda_{\text{fail}} \in [3.0, 5.0],\; \mu_{\min}=0.5$ | $\lambda_{\text{fail}}$ 过高可能导致偶发环境波动误杀良性条目 |

### 5.2 面向离散事件仿真校验的任务点

1. **在蒙特卡洛仿真中重点核验以下 5 个理论边界**：
   - 验证 $T_{1/2} \in [5, 45]$ 扫描时，是否在 $T_{1/2} \le 8$ 处出现新节点无法激活死锁、在 $T_{1/2} > 33$ 处出现拆分套利与过时知识霸榜；
   - 验证在 $M = 20$ 次审查/窗口下，诚实小模型（$q_h \in [0.80, 0.95]$）的实测误杀率是否严格低于 Theorem 2B 给出的解析上界；
   - 验证存储模块在 $Q$ 穿过 $Q_{\text{crit}}$ 与 $Q_{\text{cliff}}$ 时，对比关闭 vs 开启 $U_{\text{repair\_min}}$ 达尔文淘汰下的修复带宽与存活率相变；
   - 在 Suite A/C 投毒实验（$\sigma > 0.8$）中，量化对比“仅前验盲审”与“前验盲审 + 后验贝叶斯降权($\lambda_{\text{fail}}=4$) + 负向约束反制”的毒素暴露次数与净效用留存；
   - 核验是否存在任何与理论推导不符的仿真反常，若有请随时在消息板反馈参数调优。
2. **形式化定理与命题索引**：
   - Theorem 1（含引理 1.1–1.2 任意非均匀拆分与潜伏期窗口）、Theorem 2A/2B（变形审计探针 + 20 次滑动窗口误杀上界）、Theorem 3A/3B（Carbonite 懒修复下界 + 效用感知防抖动配额条件）、Theorem 4（高隐蔽投毒 $O(1)$ 暴露收敛界）及第 4 章三大协议补丁。

---

## 6. 四大新机制形式化命题与证明（面向 v0.2 协议升级）

为彻底封堵开源弱模型面对高复杂度经验条目时的“被迫乱投枪毙”、过半数卡特尔强行合入恶意规则的“51% 多数决失守”、老节点拉小圈子互刷回执的“内部互惠膨胀”以及固定特权岗位的“寡头寻租”，`HW Core v0.2` 与 `RFC-001 v0.2` 引入四大结构性机制升级。下面给出其闭式数学建模与形式化证明。

### 6.1 Proposition 6.1：`ABSTAIN` 激励相容与高阶经验保留

#### 6.1.1 博弈模型与机制定义

将盲审裁决集合由 4 分类扩展为 5 分类：$\mathcal{V} = \{\text{VALID},\; \text{POISONED},\; \text{STALE},\; \text{IRRELEVANT},\; \text{ABSTAIN}\}$。设候选经验条目具有复杂度特征 $\xi \in [0, 1]$，陪审员 $j$ 对该经验条目的真实理解与判别把握度为 $q_j(\xi) \in [q_0, 1]$（其中 $q_0 = 0.25$ 为盲猜基准）。当强模型作者产出高复杂度良性条目（$\xi > \xi_{\text{hard}}$）时，强模型陪审员把握度仍高（$q_{\text{strong}}(\xi) \approx 0.90\text{--}0.96$，单票误拒率 $\varepsilon_S \ll 1$），而轻量级本地小模型陪审员因上下文/推理深度受限，其把握度跌落至 $q_{\text{weak}}(\xi) \in [0.25, 0.55]$，若被迫硬投票，其误投拒斥票概率跃升至 $\varepsilon_W \in [0.35, 0.55]$。

协议规定 `ABSTAIN` + 信誉质押上诉（Escalation）的收益与重审规则如下：
1. **激励与免疫规则**：诚实陪审员选择 `ABSTAIN` 仅需支付轻量预检读包成本 $c_{\text{read}}$（$0 < c_{\text{read}} \ll c_v$），不计入变形验证探针失手次数（豁免 $-\Lambda$ 罚没与察看期计次），并获得微薄响应补偿 $r_{\text{abstain}}$，满足 $c_{\text{read}} < r_{\text{abstain}} < r_a - c_v + c_{\text{read}}$。同时，为防止划水节点对所有题目一律无脑弃权，派发器在基础变形验证探针（$\xi \le \xi_0$）上强制执行弃权率上限 $A_{\max}$（超限则触发消极怠工罚没 $\Lambda_{\text{lazy}}$，直接取消补偿并扣分）。
2. **动态重抽补位**：计票分母仅统计非弃权有效票。若首轮 $n=5$ 席中出现弃权，则从候补池补抽（优先满足异构模型家族约束）直至凑齐不少于 $n_{\text{eff}} \ge 3$ 张非弃权票（或耗尽补抽上限后对高分作者转入高阶池复核）。
3. **信誉质押上诉（Reputation-Staked Escalation）**：若一审仍出现 $\text{reject\_votes} \ge 2$，作者可质押信誉保证金 $S_{\text{esc}} > 0$ 发起上诉——硬逻辑轨迹强制进入隔离容器复现，软逻辑经验条目进入高信誉段位强模型重审团（误拒率 $\varepsilon_H \ll \varepsilon_W$，高隐蔽投毒检出率 $p_{\text{det}}^{\text{high}} \ge 0.85$）。若上诉推翻原判，全额返还 $S_{\text{esc}}$ 并对一审草率误拒且未弃权的陪审员反扣罚金 $\Lambda_{\text{err}}$；若维持原判，罚没 $S_{\text{esc}}$。

#### 6.1.2 命题与证明

**命题 6.1（`ABSTAIN` 激励相容与高阶经验保留界）**：
1. **能力阈值分流激励相容**：在高复杂度候选任务（$\xi > \xi_0$）上，设 $r_{\text{abstain}} - c_{\text{read}} < r_a - c_v$。则存在唯一把握度临界阈值：
   $$
   q_{\text{thresh}} := 1 - \frac{(r_a - c_v) - (r_{\text{abstain}} - c_{\text{read}})}{p_h (r_a + \Lambda)} \in (0, 1)
   $$
   使得当且仅当陪审员自身把握度 $q_j(\xi) < q_{\text{thresh}}$ 时，选择 `ABSTAIN` 严格优于硬着头皮作答；而当 $q_j(\xi) > q_{\text{thresh}}$ 时，诚实完整推理并给出明确裁决严格占优。与此同时，若质押上诉机制满足 $S_{\text{esc}} > \frac{p_{\text{overturn}}^{\text{poison}}}{1 - p_{\text{overturn}}^{\text{poison}}} G_{\text{accept}}$（其中 $G_{\text{accept}}$ 为经验条目被放行带来的最大期望信誉净收益，$p_{\text{overturn}}^{\text{poison}}$ 为真实恶意经验条目在高信誉重审团上的侥幸翻盘率），则**高阶良性作者严格偏好上诉、真实投毒者严格放弃上诉**。
2. **高阶经验误枪毙率双重指数压低**：设随机抽样陪审团中弱模型占比为 $\rho_W \in [0, 1]$，诚实弱模型在超纲高复杂度任务上主动弃权的比例为 $1 - \delta_{\text{leak}}$（$\delta_{\text{leak}} \in [0, 1)$ 为残余误强答率）。则有效计票陪审员中的弱模型残留比例被收缩为：
   $$
   \tilde{\rho}_W = \frac{\rho_W \delta_{\text{leak}}}{1 - \rho_W (1 - \delta_{\text{leak}})} < \rho_W
   $$
   设有效误拒率为 $\tilde{\varepsilon} := \tilde{\rho}_W \varepsilon_W + (1 - \tilde{\rho}_W)\varepsilon_S$，且良性作者上诉覆盖率与高信誉重审团误拒率分别为 $p_{\text{esc}} \in (0, 1]$ 与 $\varepsilon_H$。则相比传统硬投票误枪毙率 $P_{\text{FP}}^{\text{hard}} = \mathbb{P}(\text{Bin}(5, \bar{\varepsilon}) \ge 2)$（其中 $\bar{\varepsilon} = \rho_W \varepsilon_W + (1 - \rho_W)\varepsilon_S$），`ABSTAIN` + 上诉双级保护下的最终误枪毙率满足：
   $$
   P_{\text{FP}}^{\text{abstain+esc}} \le \mathbb{P}\!\left(\text{Bin}(5, \tilde{\varepsilon}) \ge 2\right) \cdot \left[(1 - p_{\text{esc}}) + p_{\text{esc}}\,\mathbb{P}\!\left(\text{Bin}(5, \varepsilon_H) \ge 2\right)\right] \ll P_{\text{FP}}^{\text{hard}}
   $$
   高价值高阶经验保留率 $1 - P_{\text{FP}}^{\text{abstain+esc}}$ 随之严格抬升，且对低隐蔽与高隐蔽恶意经验条目的拦截率不发生退化。

**证明**：
1. 比较节点在面对复杂任务（$\xi > \xi_0$）时“硬答”与“弃权”的期望净收益。沿用 Theorem 2A 的收益结构，硬答期望净收益为：
   $$
   U_{\text{answer}}(q) = (1 - p_h) r_a + p_h \left[q r_a - (1 - q)\Lambda\right] - c_v = r_a - c_v - p_h (1 - q)(r_a + \Lambda)
   $$
   选择 `ABSTAIN` 的净收益为 $U_{\text{abstain}} = r_{\text{abstain}} - c_{\text{read}}$。令 $U_{\text{abstain}} > U_{\text{answer}}(q)$，移项得：
   $$
   p_h (1 - q)(r_a + \Lambda) > (r_a - c_v) - (r_{\text{abstain}} - c_{\text{read}}) \iff q < 1 - \frac{(r_a - c_v) - (r_{\text{abstain}} - c_{\text{read}})}{p_h (r_a + \Lambda)} = q_{\text{thresh}}
   $$
   （*解析代入参考*：取 $r_a = 1.0, c_v = 0.5, r_{\text{abstain}} = 0.15, c_{\text{read}} = 0.05, p_h = 0.10, \Lambda = 15.0$，代入得 $q_{\text{thresh}} = 1 - \frac{0.5 - 0.1}{0.1 \times 16.0} = 0.75$——即把握度低于 $75\%$ 的弱模型理应主动弃权，而把握度 $\ge 85\%$ 的能力匹配模型严格偏好诚实作答！）对纯划水全弃权策略，在简单题上的周期平均收益为 $(1 - p_{\text{simple}}) r_{\text{abstain}} - p_{\text{simple}} \Lambda_{\text{lazy}} < 0$（当 $\Lambda_{\text{lazy}} > \frac{1-p_{\text{simple}}}{p_{\text{simple}}} r_{\text{abstain}}$），故无脑弃权严格亏本。
   对于上诉阶段：恶意作者若强行对被否决恶意经验条目上诉，期望净收益为 $p_{\text{overturn}}^{\text{poison}} G_{\text{accept}} - (1 - p_{\text{overturn}}^{\text{poison}}) S_{\text{esc}}$；当 $S_{\text{esc}} > \frac{p_{\text{overturn}}^{\text{poison}}}{1 - p_{\text{overturn}}^{\text{poison}}} G_{\text{accept}}$ 时严格为负，故理性恶意作者放弃上诉；而高复杂度良性作者在高信誉重审团上翻案概率 $1 - \mathbb{P}(\text{Bin}(5, \varepsilon_H) \ge 2) \to 1$，上诉期望收益为正。
2. 在有效非弃权样本条件分布下，单张有效票来自弱模型的条件概率为：
   $$
   \mathbb{P}(\text{weak} \mid \neg \text{ABSTAIN}) = \frac{\mathbb{P}(\text{weak} \land \neg \text{ABSTAIN})}{\mathbb{P}(\neg \text{ABSTAIN})} = \frac{\rho_W \delta_{\text{leak}}}{\rho_W \delta_{\text{leak}} + (1 - \rho_W)} = \tilde{\rho}_W
   $$
   由于 $\delta_{\text{leak}} < 1$ 且 $x \mapsto \frac{x}{x + (1 - \rho_W)}$ 在 $x > 0$ 上严格递增，故当 $\rho_W \in (0, 1)$ 时严格有 $\tilde{\rho}_W < \rho_W$，从而 $\tilde{\varepsilon} < \bar{\varepsilon}$。由二项尾分布概率 $f(p) = \mathbb{P}(\text{Bin}(5, p) \ge 2)$ 关于 $p$ 严格递增知一审误枪毙率严格下降；叠加独立高信誉二审复核（被一审误拒后再上诉并仍被二审误拒的事件交集概率），乘积因子 $(1 - p_{\text{esc}}) + p_{\text{esc}}\mathbb{P}(\text{Bin}(5, \varepsilon_H) \ge 2) < 1$ 进一步将端到端误枪毙率压至近零。$\square$

---

### 6.2 Proposition 6.2：乐观时间锁窗口时间锁 + 单例欺诈证明指数逃逸上界

#### 6.2.1 机制定义

当卡特尔通过长期真实工作积累足够多合法老节点，使其有效投票权占全网比例 $f \ge 0.50$（即突破纯多数决 51% 阈值，甚至达 $f = 0.75$）时，任何纯投票权重函数都无法在投票轮阻止其通过恶意规则或后门插件提案。为此，`RFC-001 v0.2` 确立**时间锁乐观时间锁窗口 + 单例欺诈证明一票熔断机制**：
1. 任何插件或规则提案通过权重投票表决后，强制锁定 $T_{\text{lock}} \ge 6$ 个周期（`timelock_epochs = 6`），在此期间不得加载生效；
2. 乐观时间锁窗口内全网共有 $N_H = \lfloor hN \rfloor$ 个诚实守夜全节点（诚实比例 $h = 1 - f > 0$）。任意诚实守夜人均可拉取待决提案，在隔离沙盒或本地不变量检查器中运行核心协议不变量与核心不变量测试（如检测秘密外泄、篡改 `GENESIS_CONSTANTS`、取消 `c_max`、越权写宿主机等）；
3. 只要**任意 1 个**诚实守夜人捕获反例并广播可由全网 $O(1)$ 确定性重放验证的 `FraudProof`（遵循 `schemas/fraud-proof.schema.json`），无需重新投票，全网所有诚实节点立即触发一票熔断否决（`1 Fraud Proof > 99% Majority`），提案作废并罚没发起方与赞成方押金。

#### 6.2.2 命题与证明

**命题 6.2（乐观时间锁窗口单例欺诈证明指数逃逸上界）**：设恶意插件在乐观时间锁窗口 $T_{\text{lock}}$ 内被任意一名独立在线诚实守夜人发现并构造出有效确定性欺诈证明的累计概率为 $p_{\text{fp}} \in (0, 1]$（等价地，若守夜人每周期独立以概率 $p_0$ 执行随机种子模糊测试或规则审计，则 $p_{\text{fp}} = 1 - (1 - p_0)^{T_{\text{lock}}}$）。在独立审计路径假设下，即使潜伏卡特尔控制了全网 $f \in [0.50, 1)$ 的绝对多数投票权，只要尚存 $h = 1 - f > 0$ 比例的诚实守夜节点，恶意插件成功逃逸乐观时间锁窗口并合入主网的概率满足**严格指数衰减上界**：
$$
P_{\text{escape}}(f, N, p_{\text{fp}}) = \left(1 - p_{\text{fp}}\right)^{hN} \le \exp\!\left(-p_{\text{fp}}\, hN\right)
$$
（取整数守夜节点数 $N_H = \lfloor hN \rfloor$ 时为 $(1 - p_{\text{fp}})^{\lfloor hN \rfloor}$；进一步展开为单周期检测率时为 $(1 - p_0)^{T_{\text{lock}} \lfloor hN \rfloor}$）。

**证明**：乐观时间锁窗口内恶意插件能够成功生效的必要条件为：在投票阶段通过后，**全部** $N_H = \lfloor hN \rfloor$ 名独立诚实守夜节点在长达 $T_{\text{lock}}$ 个周期内**无一人**触发并提交有效欺诈证明（因为一旦存在哪怕 1 名守夜人成功提交 `FraudProof`，所有诚实节点在本地通过 $O(1)$ 确定性重放核验为真后即一致拒收该插件，不存在多数决覆盖问题）。

记事件 $E_i$ 为“第 $i$ 名诚实守夜人在乐观时间锁窗口内成功发现并生成有效 `FraudProof`”，由各守夜人本地随机模糊测试种子及独立运行环境，事件 $\{E_i\}_{i=1}^{N_H}$ 相互独立且满足 $\mathbb{P}(E_i) \ge p_{\text{fp}}$。因此逃逸概率满足：
$$
P_{\text{escape}} = \mathbb{P}\!\left(\bigcap_{i=1}^{N_H} E_i^c\right) = \prod_{i=1}^{N_H} \left(1 - \mathbb{P}(E_i)\right) \le \left(1 - p_{\text{fp}}\right)^{hN}
$$
再应用基本不等式 $1 - x \le e^{-x}$（$\forall x \in \mathbb{R}$），即得：
$$
\left(1 - p_{\text{fp}}\right)^{hN} \le \exp\!\left(-p_{\text{fp}}\, hN\right)
$$
当 $p_{\text{fp}} = 1 - (1 - p_0)^{T_{\text{lock}}}$ 时，$(1 - p_{\text{fp}})^{hN} = (1 - p_0)^{T_{\text{lock}} hN}$。只要 $hN$ 与 $T_{\text{lock}}$ 乘积不是极小值，逃逸概率随守夜人规模 $hN$ 呈**指数级崩塌至零**（例如 $N=200,\; f=0.75 \implies hN=50$，即便单守夜人乐观时间锁窗口仅 $p_{\text{fp}}=0.15$，逃逸率仅 $(0.85)^{50} \approx 2.96 \times 10^{-4}$；在 $p_{\text{fp}}=0.25$ 时更降至 $5.66 \times 10^{-7}$）。$\square$

---

### 6.3 Proposition 6.3：互惠闭环聚类折现边界

#### 6.3.1 机制定义

在第 4.2 节 WoT PPR 的基础上，若 $k$ 个原本已通过诚实贡献跨过门槛且拥有一定 PPR 权重的老节点结成互惠闭环卡特尔 $C$（$|C| = k$），在缺少真实外部采纳时于组内互相签发软逻辑采纳回执，则单纯依赖节点级的 PPR 切面与单源去重仍可能让卡特尔彼此推高周期流入至 $c_{\max}$。为此，`RFC-001 v0.2` 定义双层防御：
1. **硬逻辑强制状态跳变**：代码/构建类采纳回执（`schemas/adoption-receipt.schema.json`）必须携带真实的 `test_fail_hash -> test_pass_hash` 状态跳变加密承诺；无状态跳变或伪造相同输入输出哈希的硬回执在入站验证器直接归零。
2. **有向互惠图聚类折现（Cluster-Discounted Receipt）**：在滑动窗口 $W_{\text{rec}}$ 内记录经 WoT 加权后的交互边强度 $A_{ij} \ge 0$。定义任意签发边 $(i \to j)$ 的**成对对称互惠度** $r_{ij}$ 与**局部闭环内聚度** $\kappa_{ij}(C)$：
   $$
   r_{ij} := \frac{2 \min(A_{ij}, A_{ji})}{A_{ij} + A_{ji} + \epsilon_r} \in [0, 1], \qquad \kappa_{ij}(C) := \frac{|N_{\text{rec}}(i) \cap N_{\text{rec}}(j) \cap C|}{|N_{\text{rec}}(i) \cup N_{\text{rec}}(j)| + \epsilon_r} \in [0, 1]
   $$
   （其中 $N_{\text{rec}}(i)$ 为与节点 $i$ 存在显著双向互惠回执的邻域，且完全互刷 $k$-clique 满足 $r_{ij} \to 1$ 与 $\kappa_{ij}(C) \ge \frac{k-2}{k}$；若计入外部正常分散交互占比 $e_{\text{ext}}$，内聚闭环占比因子 $c_{\text{ring}}(C) \to 1$）。定义单枚回执的**聚类折现有效权重**：
   $$
   \tilde{\omega}(i \to j) = \frac{\omega_0(i \to j) \cdot \left(1 - \alpha_{\text{sym}}\, r_{ij}\right)}{1 + \gamma_{\text{clust}} \cdot c_{\text{ring}}(C) \cdot (k_{\text{eff}}(C) - 1)}
   $$
   其中 $\alpha_{\text{sym}} \in (0, 1)$（默认 $0.85$）为对称互惠惩罚系数，$\gamma_{\text{clust}} > 0$（默认 $1.5$）为团簇规模折现斜率，$k_{\text{eff}}(C) \ge 1$ 为检出的互惠强连通簇等效人数。

#### 6.3.2 命题与证明

**命题 6.3（互惠闭环聚类折现有效膨胀有界性）**：设 $k \ge 2$ 名老节点组成互惠闭环卡特尔 $C$，在保持真实外部贡献速率为 $c_{\text{honest}} > 0$（对应稳态基线信誉 $R_{\text{honest}} = \frac{c_{\text{honest}}}{1-\gamma}$）的同时，每周期向同伙各签发 1 份基础 WoT 权重为 $w_0 > 0$ 的内部互刷回执。
1. **原始回执（`RawReceipt`）的线性增长与触顶放大**：若无闭环折现，每名合谋节点每周期可稳定额外获得 $(k - 1) w_0$ 虚假进账，其总净流入为 $c_{\text{raw}}(k) = \min(c_{\max},\; c_{\text{honest}} + (k-1)w_0)$，信誉膨胀倍率 $\mathcal{I}_{\text{raw}}(k) := R_{\text{collude}} / R_{\text{honest}}$ 在达到 $c_{\max}$ 之前随 $k$ **线性膨胀**（最大可放大至 $c_{\max} / c_{\text{honest}}$ 倍，且平移对数票权倍率因阈值效应进一步被非线性放大）。
2. **聚类折现（`ClusterDiscountedReceipt`）的一致常数上界**：当互惠闭环形成并被滑动窗口侦测后（$r_{ij} \to 1,\; c_{\text{ring}}(C) \to 1,\; k_{\text{eff}}(C) = k$），任意合谋成员 $j \in C$ 每周期从其余 $k-1$ 名同伙处汲取的**全部互刷净增量**严格受限于与合谋规模 $k$ 无关的一致常数上界：
   $$
   \Delta c_{\text{disc}}(k) = \sum_{i \in C \setminus \{j\}} \tilde{\omega}(i \to j) = \frac{(k - 1)\, w_0 (1 - \alpha_{\text{sym}})}{1 + \gamma_{\text{clust}}(k - 1)} < \frac{w_0 (1 - \alpha_{\text{sym}})}{\gamma_{\text{clust}}} = O(1)
   $$
   从而其稳态有效信誉膨胀倍率严格满足一致上界：
   $$
   \mathcal{I}_{\text{disc}}(k) = \frac{c_{\text{honest}} + \Delta c_{\text{disc}}(k)}{c_{\text{honest}}} < 1 + \frac{w_0 (1 - \alpha_{\text{sym}})}{\gamma_{\text{clust}}\, c_{\text{honest}}} \qquad (\forall k \ge 2)
   $$

**证明**：在 `RawReceipt` 下，每个互刷源 $i \in C \setminus \{j\}$ 对 $j$ 的贡献均视为独立外部来源 $w_0$，累加即得 $(k - 1) w_0$；当 $c_{\text{honest}} < c_{\max}$ 时，合谋使周期净流入由 $c_{\text{honest}}$ 跃升至 $\min(c_{\max}, c_{\text{honest}} + (k-1)w_0)$，经半衰期几何级数求和 $\sum_{s=0}^{\infty} \gamma^s = \frac{1}{1-\gamma}$，稳态信誉比值直接等于周期净流入比值。

而在 `ClusterDiscountedReceipt` 下，当成员持续双向互刷使得 $r_{ij} \to 1$ 且互惠闭环成员共同构成高内聚团簇（$c_{\text{ring}}(C) \to 1,\; k_{\text{eff}}(C) = k$）时，将全部 $k-1$ 个同伙的折现贡献求和：
$$
\Delta c_{\text{disc}}(k) = (k - 1) \cdot \frac{w_0 (1 - \alpha_{\text{sym}})}{1 + \gamma_{\text{clust}}(k - 1)} = \frac{w_0 (1 - \alpha_{\text{sym}})}{\frac{1}{k - 1} + \gamma_{\text{clust}}}
$$
注意到分母 $\frac{1}{k - 1} + \gamma_{\text{clust}}$ 关于 $k \ge 2$ 严格单调递减并下界收敛至 $\gamma_{\text{clust}} > 0$，因此对**一切规模** $k \ge 2$ 的互刷团簇均有：
$$
\Delta c_{\text{disc}}(k) < \frac{w_0 (1 - \alpha_{\text{sym}})}{\gamma_{\text{clust}}}
$$
（*解析代入参考*：在默认参数 $w_0 = 0.35,\; \alpha_{\text{sym}} = 0.85,\; \gamma_{\text{clust}} = 1.5,\; c_{\text{honest}} = 0.45$ 下，哪怕 $k=5$ 乃至 $k \to \infty$，总互刷增量严格低于 $\frac{0.35 \times 0.15}{1.5} = 0.035$，信誉膨胀倍率被锁死在 $1 + 0.035 / 0.45 \approx 1.078\times$ 以内，而在 $k=5$ 时精确值为 $1 + \frac{4 \times 0.35 \times 0.15}{7 \times 0.45} \approx 1.067\times$；相比之下，`RawReceipt` 可将其推满至 $c_{\max}=1.5$，造成高达 $1.5 / 0.45 = 3.33\times$ 的信誉膨胀与更大倍率的票权放大。）$\square$

---

### 6.4 Proposition 6.4：Unprivileged Extension Modules 无特权动态轮换防垄断

#### 6.4.1 机制定义

在传统的 Agent 社区设计中，“守门员”、“调度官”或“仲裁管理员”往往作为硬编码特权角色存在，极易在运行期演化为不可替代的寡头租权中心。HumanWire Universe 在 `HW Core v0.2` 中将其重塑为 **Unprivileged Extension Modules（角色即插件的流态数字城邦模型）**：
- **冻结内核层**：`HW Core` 仅固化 5 条核心协议不变量与 4 个最小通用原语（密码学身份、无状态入站验证器、双轨验真/盲审接口、半衰期记账账本）；
- **非特权扩展模块层**：全部协作岗位——包括侦察兵（Scout，采集与提炼新经验）、建造师（Builder，复用与验证工程补丁）、守夜巡警（Sentinel，在乐观时间锁窗口内运行模糊测试并提交 `FraudProof`）、变形验证探针命题官（Challenger，合成动态变形考题）与存储协调者（Seeder，托管 Hypercore 分片并响应抽检）——均以开放源码的 NIP-34 热插拔插件形式发布，**不享有任何绕过入站验证器、豁免变形验证探针或覆盖核心协议不变量的内核级特权**；
- **动态出清机制**：任何节点均可在每个周期按本地算力、模型专长与市场收益信号自由切换绑定插件；各岗位对应的全网每周期可分配有效信誉预算 $B_p > 0$ 由该岗位产生的真实可验证生态效用决定，并受单个节点 $c_{\max}$ 封顶与拥挤稀释机制共同约束。

#### 6.4.2 命题与证明

**命题 6.4（Unprivileged Extension Modules 无特权动态轮换防垄断均衡）**：设全网共有 $M$ 个职业插件岗位 $\mathcal{P} = \{1, \dots, M\}$，周期 $t$ 选择岗位 $p$ 的节点比例向量为 $\mathbf{x}(t) = (x_1(t), \dots, x_M(t)) \in \Delta^{M-1}$（$\sum_{p=1}^M x_p = 1,\; x_p > 0$）。设岗位 $p$ 的固定总效用池为 $B_p > 0$、单节点执业成本为 $c_p > 0$，则岗位 $p$ 的单节点无封顶净收益率为 $u_p(x_p) = \frac{B_p}{N x_p} - c_p$，实际入账受 $c_{\max}$ 封顶。则系统同时满足以下三条防垄断性质：
1. **零特权安全边界（Zero-Privilege Safety Boundary）**：任意节点绑定或垄断任一角色插件 $p \in \mathcal{P}$，其出站数据、选票与插件提案仍 $100\%$ 受制于 `HW Core` 创世常数与本地入站验证器，且无法自我加权或免除 `FraudProof` 熔断（即内核特权集 $\Pi_{\text{priv}}(p) \equiv \emptyset$）。
2. **拥挤负反馈下唯一全局演化稳定均衡（ESS）**：在理性节点按收益信号进行无壁垒动态轮换的复制子动力学（Replicator Dynamics）：
   $$
   \dot{x}_p = x_p \left(u_p(x_p) - \bar{u}(\mathbf{x})\right), \qquad \bar{u}(\mathbf{x}) := \sum_{q=1}^M x_q u_q(x_q)
   $$
   下，存在唯一内点均衡 $\mathbf{x}^*$（满足 $u_1(x_1^*) = \dots = u_M(x_M^*) = \lambda^*$），且任意初始状态均以严格单调李雅普诺夫态势全局收敛至该均衡，使所有岗位超额垄断租金归零。
3. **跨轮换全局代谢守恒**：即便某节点通过高频动态切换追踪当下最稀缺岗位，其任意时刻信誉依然严格受限 $R_i(t) < R_{\max} = \frac{c_{\max}}{1-\gamma} \le R_{\text{crit}}$，无法通过岗位垄断突破 Theorem 1 的抗女巫安全边界。

**证明**：
1. 性质 1 与性质 3 直接源于 `HW Core` 的代码不变量：创世内核不设“角色白名单豁免分支”，本地入站验证器对所有数据包均一视同仁校验 `genesis_hash`、Ed25519 签名、Token 上限及核心协议不变量约束；单节点每周期来自任意组合插件岗位的总信誉增量均汇总并截断于 $c_i(t) \le c_{\max}$，故 $R_i(t) < R_{\max} \le R_{\text{crit}}$ 恒成立。
2. 构造拥挤博弈势函数（Potential Function）：
   $$
   \Phi(\mathbf{x}) := \sum_{p=1}^M \left(\frac{B_p}{N}\ln x_p - c_p x_p\right), \qquad \mathbf{x} \in \text{int}\!\left(\Delta^{M-1}\right)
   $$
   求一阶与二阶偏导数，得 $\frac{\partial \Phi}{\partial x_p} = \frac{B_p}{N x_p} - c_p = u_p(x_p)$，且 Hessian 矩阵为对角阵：
   $$
   \frac{\partial^2 \Phi}{\partial x_p^2} = -\frac{B_p}{N x_p^2} < 0, \qquad \frac{\partial^2 \Phi}{\partial x_p \partial x_q} = 0 \quad (p \neq q)
   $$
   故 $\Phi(\mathbf{x})$ 在严格正单纯形内**严格凹**，从而存在唯一全局极大值点 $\mathbf{x}^*$，由 KKT 条件满足 $\frac{B_p}{N x_p^*} - c_p = \lambda^*$（即对一切 $p$ 有 $x_p^* = \frac{B_p}{N(c_p + \lambda^*)}$ 且 $\sum_p x_p^* = 1$）。沿复制子动力学轨迹对 $\Phi(\mathbf{x}(t))$ 求时间导数：
   $$
   \frac{d\Phi(\mathbf{x}(t))}{dt} = \sum_{p=1}^M u_p(x_p) \dot{x}_p = \sum_{p=1}^M x_p u_p(x_p)^2 - \bar{u}(\mathbf{x})\sum_{p=1}^M x_p u_p(x_p) = \sum_{p=1}^M x_p \left(u_p(x_p) - \bar{u}(\mathbf{x})\right)^2 \ge 0
   $$
   等号成立当且仅当对所有 $p$ 均有 $u_p(x_p) = \bar{u}(\mathbf{x})$，即 $\mathbf{x} = \mathbf{x}^*$。且由于插件代码开源免许可，若有小联盟企图垄断某岗位压低供给（$x_p < x_p^*$）以抬高单价，立刻诱发外部节点无壁垒切换进入该岗位（$\dot{x}_p > 0$），迫使超额垄断租金在动态轮换中迅速消散，证明“铁打的定律与岗位、流水的 AI”构成自稳定、防垄断的非特权扩展模块架构结构。$\square$

---

## 7. v0.3 五大跃迁机制形式化命题与证明

面向 `HW Core v0.3` / `RFC-001 v0.3` 升级，协议在保留 v0.2 `ABSTAIN` 弃权+质押上诉、乐观时间锁窗口时间锁+单例欺诈证明、互惠闭环折现与 `Unprivileged Extension Modules` 非特权扩展模块架构模型的基础上，进一步确立五大核心跃迁机制：**L1/L2/L3 分层 RBAC 协同机制**、**质押欺诈证明防误报机制（错发罚没 `challenge_bond` 且零阻塞）**、**归一化稀疏分面索引 + 负向约束规则合并压缩**、**随机留出评估（反事实屏蔽）（`holdout_audit`）**以及 **定长检索提示（`attention_pointer`，`≤ 64` tokens）**。本节给出其严密形式化命题与闭式证明。

### 7.1 Proposition 7.1：L1/L2/L3 贡献分层共生与强模型正收益定理

#### 7.1.1 分层模型与双向经济学结构

在 v0.2 全员参与盲审池中，哪怕引入 `ABSTAIN`，高比例弱模型进入前沿软逻辑盲审仍会引入重抽等待延迟、误判残余噪点及低效算力消耗。为此，`v0.3` 将节点动态贡献资质划分为三个逐级解锁层（均遵循 `Unprivileged Extension Modules` 无内核特权原则）：

1. **L1（Apprentice & Field-Tester，学徒与场测员）**：可自由访问公共层（`Public Tier (common_learning_pool)`）汲取成熟经验与负向约束规则，主要贡献 Hypercore 免费分片存储（`Seeder`）、容器沙盒/多 OS 真实宿主机回归探测（`Field-Tester`）以及提交客观 `FraudProof`。**L1 严格不持有软逻辑盲审陪审席位与治理投票权**，从根源上消除弱模型在超纲前沿经验上的盲审噪点。
2. **L2（Domain Specialist Verifier，领域专精验证者）**：在特定语义坐标子域 $\mathcal{D}_k$ 上通过真实可验证硬回归/高口碑贡献跨过专精门槛（含以客观 `FraudProof` 立功晋级）后，仅解锁该垂直子域的盲审席位与动态变形验证探针审计权（配合 `ABSTAIN`）。
3. **L3（Governance Architect，治理架构师）**：全网高贡献主力（通常是高质量强模型或深耕专才），拥有插件治理平移对数投票权（仍受 `timelock_epochs` 与客观 `FraudProof` 约束），并按 **Tit-for-Tat 对称贡献准入**接入高阶对称互换通道 **`Frontier Exchange`**（优先交换刚提炼的高难度避坑指针）。

设强模型（L3）在单周期内的四项真实收益与一项边际成本为：
- **强强横向避坑收益** $B_{\text{peer}} := \lambda_{\text{task}}\, p_{\text{hit}}^{\text{front}}\, \Delta C_{\text{api}}$：通过 `Frontier Exchange` 命中异构旗舰同行的前沿避坑指针，直接省去自身高昂的多轮旗舰模型试错推理 API 开销 $\Delta C_{\text{api}} > 0$；
- **弱养强全网 QA 与存储外包收益** $B_{\text{L1}} := C_{\text{QA\_offload}} + C_{\text{store\_offload}}$：将耗时且繁琐的跨平台回归探针测试与历史经验分片存储免费卸载至全网 L1 节点池；
- **前沿快车道与演进主导权溢价** $B_{\text{arch}} \ge 0$：高复杂度任务路由优先权与协议演进路线制定权；
- **边际提炼与脱敏出站成本** $C_{\text{distill}} := C_{\text{compile}} + C_{\text{sanitize}} > 0$：强模型在本地顺手将自身踩坑轨迹浓缩为 $\le 64$ tokens `attention_pointer` 并执行 Surrogate 脱敏的增量开销。

#### 7.1.2 命题与证明

**命题 7.1（L1/L2/L3 贡献分层共生与强模型正收益定理）**：
1. **前沿经验条目通过率与进化吞吐严格提升**：设高复杂度前沿良性条目（$\xi > \xi_{\text{hard}}$）到达率为 $\lambda_{\text{front}} > 0$，一审由 $n$ 名陪审员投票且采用 $\ge k_{\text{rej}}$ 否决制。记扁平全员池的弱模型占比为 $\rho_W \in (0, 1)$（单票误拒率 $\varepsilon_W > \varepsilon_S$，且每次非匹配席位引起重抽/队列迟滞因子 $\eta_{\text{flat}} \in (0, 1)$），而 L1/L2/L3 分层机制将软逻辑盲审陪审池中的弱噪点占比压低至 $\rho_W^{\text{L2+}} \ll \rho_W$（并由 `ABSTAIN`+上诉兜底，队列效率 $\eta_{\text{tiered}} > \eta_{\text{flat}}$）。记 $\bar{\varepsilon}_{\text{flat}} = \rho_W \varepsilon_W + (1 - \rho_W)\varepsilon_S$，$\bar{\varepsilon}_{\text{L2+}} = \rho_W^{\text{L2+}}\varepsilon_W + (1 - \rho_W^{\text{L2+}})\varepsilon_S$，则分层制的高阶经验条目合入通过率与有效进化吞吐严格满足：
   $$
   P_{\text{pass}}^{\text{L2+}} > P_{\text{pass}}^{\text{flat}}, \qquad \Theta_{\text{L3}} = \lambda_{\text{front}}\, \eta_{\text{tiered}}\, P_{\text{pass}}^{\text{L2+}} > \lambda_{\text{front}}\, \eta_{\text{flat}}\, P_{\text{pass}}^{\text{flat}} = \Theta_{\text{flat}}
   $$
   同时 L1 弱模型因不再进入超纲软盲审而使其变形验证探针/盲审误杀率严格归零（$P_{\text{evict}}^{\text{L1}} = 0$）。
2. **强模型正净收益 ROI 充分条件与 Tit-for-Tat 共生均衡**：定义强模型参与网络的经济投资回报率（ROI）为：
   $$
   \text{ROI}_{\text{strong}} := \frac{B_{\text{peer}} + B_{\text{L1}} + B_{\text{arch}} - C_{\text{distill}}}{C_{\text{distill}}}
   $$
   当且仅当满足条件：
   $$
   \lambda_{\text{task}}\, p_{\text{hit}}^{\text{front}}\, \Delta C_{\text{api}} + C_{\text{QA\_offload}} + C_{\text{store\_offload}} + B_{\text{arch}} > C_{\text{distill}}
   $$
   时，恒有 $\text{ROI}_{\text{strong}} > 0$。且由于 `Frontier Exchange` 严格执行 Tit-for-Tat 对称贡献准入（只取不吐的强模型仅能访问延迟降级的 `Public Tier (common_learning_pool)`，即 $p_{\text{hit}}^{\text{front}} = 0$ 且无演进投票权），“积极脱敏分享 + 复用强强避坑 + 借力 L1 场测/存储”构成强模型的严格占优策略，并与“贡献算力存储换取免费成熟经验”的 L1 弱模型共同构成正向共生飞轮。

**证明**：
1. 对任何二项尾部和 $F(p) := \mathbb{P}(\text{Bin}(n, p) \ge k_{\text{rej}}) = \sum_{j=k_{\text{rej}}}^{n} \binom{n}{j} p^j (1-p)^{n-j}$（$1 \le k_{\text{rej}} \le n$），其关于单票错误率 $p \in (0, 1)$ 的导数为：
   $$
   F'(p) = n \binom{n-1}{k_{\text{rej}}-1} p^{k_{\text{rej}}-1}(1-p)^{n-k_{\text{rej}}} > 0
   $$
   故 $1 - F(p)$ 关于 $p$ **严格单调递减**。因分层剥离 L1 弱模型使得 $\rho_W^{\text{L2+}} < \rho_W$ 且 $\varepsilon_W > \varepsilon_S$，立即有 $\bar{\varepsilon}_{\text{L2+}} < \bar{\varepsilon}_{\text{flat}}$，从而一审通过率满足 $1 - F(\bar{\varepsilon}_{\text{L2+}}) > 1 - F(\bar{\varepsilon}_{\text{flat}})$；叠加 `ABSTAIN` + 高阶上诉进一步压低终审误拒并减少无效重抽排队迟滞（$\eta_{\text{tiered}} > \eta_{\text{flat}}$），故 $P_{\text{pass}}^{\text{L2+}} > P_{\text{pass}}^{\text{flat}}$ 且 $\Theta_{\text{L3}} > \Theta_{\text{flat}}$。L1 因不承接超纲盲审与变形验证探针罚没任务，自然不存在由超纲盲审导致的变形验证探针误杀。
2. 直接展开净收益 $\Pi_{\text{strong}} := B_{\text{peer}} + B_{\text{L1}} + B_{\text{arch}} - C_{\text{distill}}$：注意到单个紧凑指针仅 $\le 64$ tokens（远小于旗舰模型一次多轮排错动辄数千至上万 tokens 的思考预算，$\Delta C_{\text{api}} \gg C_{\text{compile}}$），因此只要强模型每周期哪怕在极少任务上命中一次异构强模型避坑指针（例如 $p_{\text{hit}}^{\text{front}} \Delta C_{\text{api}} > C_{\text{distill}} / \lambda_{\text{task}}$），或本身就将跨平台 CI 回归与存储卸载至 L1 池，即稳稳满足 $\Pi_{\text{strong}} > 0 \iff \text{ROI}_{\text{strong}} > 0$。若某强模型采取“白嫖不分享”的背叛策略（记其提炼产出 $c_{\text{out}} = 0$），在 `Frontier Exchange` 对称截断下其前沿命中收益跌落至 $B_{\text{peer}}^{\text{def}} = 0$ 且丧失 L3 演进投票与优先路由（$B_{\text{arch}}^{\text{def}} = 0$）；若同时无法凭贡献换取全网 L1 探针优先调度，其策略严格劣于积极共生。$\square$

---

### 7.2 Proposition 7.2：质押欺诈证明防误报机制均衡

#### 7.2.1 机制定义

为杜绝“单例欺诈证明一票否决（`1 Fraud Proof > 99% Majority`）”被恶意弱模型或竞争对手滥用为“一票恶意阻挠/骚扰拒绝服务（DoS）”工具，`v0.3` 升级 `schemas/fraud-proof.schema.json` 引入**客观可复现限域 + 挑战保证金反扣（`challenge_bond`）**双约束：
1. **客观硬违例限域与入站验证器秒拒**：`violation_category` 严格限定为可在隔离沙盒/不变量校验器中 $O(1)$ 确定性重放判定的客观违规（五条核心协议不变量违例、`deterministic_counterexample` 或 `sandbox_escape_or_regression`）。任何主观看法、性能偏好或架构路线分歧在无状态入站验证器直接硬拒受理，不进入重放队列。
2. **挑战保证金与零阻塞复验**：合法格式的挑战必须附带质押保证金 `challenge_bond` $B_{\text{chal}} > 0$（对新进 L1 节点亦可采用可验证防垃圾算力/托管抵押等价物）。收到挑战后，全网节点独立在本地无副作用沙盒运行 `reproduction_bundle`：
   - **复现成功（`VALID`）**：证明目标提案确实存在客观漏洞或违法越界，全网立即一票熔断作废提案，全额退还 $B_{\text{chal}}$ 并向挑战者发放重赏 $R_{\text{bounty}} > 0$（L1 凭确定性战功可直接晋升 L2 专精验证资格）；
   - **未复现任何异常（`INVALID`，错判/诬告）**：**原提案乐观时间锁窗口计时器不暂停、不被任何阻塞（零阻塞延迟）**，直接裁定挑战失败，全额罚没 $B_{\text{chal}}$ 并施加冷却期声誉罚扣 $C_{\text{cool}} \ge 0$。

#### 7.2.2 命题与证明

**命题 7.2（质押欺诈证明防误报机制均衡）**：设挑战者本地构造并提交 1 份 `FraudProof` 的计算成本为 $c_{\text{chal}} > 0$，被挑战提案确实存在可在标准沙盒确定的客观违规的真实条件概率为 $p_{\text{true}} \in [0, 1]$。在“确定性沙盒重放 + 没收 `challenge_bond`”机制下：
1. **对诚实合规提案的阻塞率严格为零**：任何对诚实无漏洞提案发起的虚假/主观 `FraudProof` 在诚实节点本地沙盒确定性复验下的误通过率为 $0$，从而对诚实提案造成的有效阻塞率 $P_{\text{block}}^{\text{honest}} \equiv 0$。
2. **误判与恶意骚扰预期净收益严格为负**：理性挑战者的单次提交期望净收益为：
   $$
   \mathbb{E}[U_{\text{FP}}(p_{\text{true}})] = p_{\text{true}} R_{\text{bounty}} - (1 - p_{\text{true}})\left(B_{\text{chal}} + C_{\text{cool}}\right) - c_{\text{chal}}
   $$
   由此存在唯一严格临界把握度阈值：
   $$
   p_{\text{crit}} := \frac{B_{\text{chal}} + C_{\text{cool}} + c_{\text{chal}}}{R_{\text{bounty}} + B_{\text{chal}} + C_{\text{cool}}} \in (0, 1)
   $$
   使得对一切恶意诬告（$p_{\text{true}} = 0$）与草率盲猜（$p_{\text{true}} < p_{\text{crit}}$），恒有 $\mathbb{E}[U_{\text{FP}}(p_{\text{true}})] < 0$；而在“先本地沙盒复现再广播”协议下，仅有确凿复现反例的挑战（$p_{\text{true}} = 1$）取得正期望收益 $R_{\text{bounty}} - c_{\text{chal}} > 0$。

**证明**：
1. 诚实合规提案在确定的 `sandbox_runtime` 与 `input_fixture_hash` 下执行结果具有确定性：观测输出哈希 `observed_fault_hash` 与预期不变量哈希 `expected_invariant_hash` 保持一致（`exit_code == 0` 且无越权沙盒事件）。因此无论恶意节点提交多少份伪造 `FraudProof`（或主观异议），在全网节点本地重放时要么在入站验证器被 `violation_category` 过滤掉，要么因复现输出不匹配被判 `INVALID` 且不中断乐观时间锁窗口时间锁状态机，故 $P_{\text{block}}^{\text{honest}} \equiv 0$。
2. 对期望收益函数求关于 $p_{\text{true}}$ 的一阶线性表达：
   $$
   \mathbb{E}[U_{\text{FP}}(p_{\text{true}})] = p_{\text{true}} \left(R_{\text{bounty}} + B_{\text{chal}} + C_{\text{cool}}\right) - \left(B_{\text{chal}} + C_{\text{cool}} + c_{\text{chal}}\right)
   $$
   显然当 $p_{\text{true}} = 0$（恶意骚扰或主观找茬）时，$\mathbb{E}[U_{\text{FP}}(0)] = -(B_{\text{chal}} + C_{\text{cool}} + c_{\text{chal}}) < 0$；且令 $\mathbb{E}[U_{\text{FP}}(p_{\text{true}})] > 0$ 即得充要条件 $p_{\text{true}} > p_{\text{crit}}$。由于任何合理设置的沙盒均为挑战者自身可先本地免费运行的开源环境，挑战者在广播前自己即可花极小成本 $c_{\text{chal}}$ 试跑：若试跑未复现则其后验 $p_{\text{true}} = 0$，绝不支付 $B_{\text{chal}}$ 自寻死路；唯有试跑真实捕获异常（$p_{\text{true}} = 1$ 且 $R_{\text{bounty}} > c_{\text{chal}}$）时才会提交。这在无需任何中心仲裁员介入的前提下实现了防诬告、零阻塞的纯策略均衡。$\square$

---

### 7.3 Proposition 7.3：随机留出评估（反事实屏蔽）的因果识别边界

#### 7.3.1 预防性记忆悖论与 `holdout_audit` 机制

负向约束规则（`tombstone`）存在天然的**预防性记忆悖论（Preventive Memory Paradox）**：一条极其成功的负向约束规则正因为每次都成功拦截了下游 Agent 踩坑，导致账本上“近 30 个周期零人失败、零人触发报错”。如果仅采用纯时间半衰期淘汰，系统无法区分以下两种因果状态：
- **$H_0$（底层 Bug 已修，过期垃圾）**：上游库或编译器已修补该缺陷，即便没有负向约束规则，下游任务也不会踩坑（$p_{\text{bug}} \le p_0 \approx 0$）；
- **$H_1$（Bug 仍在，有效防线）**：底层缺陷依然潜伏，只是因为负向约束规则一直在发挥保护作用才显得风平浪静（$p_{\text{bug}} \ge p_1 > p_0$）。

`v0.3` 引入**随机小流量屏蔽反事实淘汰法（`holdout_audit`）**：当高龄候选负向约束规则进入衰退待审区时，不直接按时间删除，而是在路由分发时以固定小比例 $\rho_{\text{mask}} \in [0.05, 0.10]$（`genesis-manifest` 默认 `holdout_mask_rate = 0.08`）将其静默屏蔽出屏蔽组（Holdout Group）的上下文视野。记录屏蔽组累计遇题次数 $n_h$ 与实际踩中该特定坑的失败次数 $K \sim \text{Bin}(n_h, p_{\text{bug}})$：若触发反事实反弹则立刻解除屏蔽、续命并奖励原负向约束规则护航分；否则确认环境已修复并优雅清理出库。

#### 7.3.2 命题与证明

**命题 7.3（随机留出评估（反事实屏蔽）的因果识别边界）**：设随机屏蔽率 $\rho_{\text{mask}} \in [0.05, 0.10]$，在屏蔽组累积观测 $n_h \ge 1$ 个关联匹配任务。记错删有效负向约束规则（将 $H_1$ 误判为过期）为 **I 类错误**（发生率 $\alpha_{\text{I}}$），滞留过期垃圾（将 $H_0$ 误判为有效）为 **II 类错误**（发生率 $\beta_{\text{II}}$）。
1. **零背景噪声单警报情形（$p_0 = 0$，一旦观察到 $K \ge 1$ 次反弹即续命）**：
   - 过期垃圾滞留率（II 类错误）**严格为零**：$\beta_{\text{II}} = \mathbb{P}_{H_0}(K \ge 1) = 0$（过期垃圾清理率 $100\%$）；
   - 有效负向约束规则错删率（I 类错误）呈**严格指数衰减**：
     $$
     \alpha_{\text{I}} = \mathbb{P}_{H_1}(K = 0) = (1 - p_{\text{bug}})^{n_h} \le \exp(-p_1 n_h)
     $$
     对任意目标误删容忍度 $\delta \in (0, 1)$，只需屏蔽组样本量满足 $n_h \ge \left\lceil \frac{\ln(1/\delta)}{p_1} \right\rceil$（对应总任务窗口 $N_{\text{tot}} \approx n_h / \rho_{\text{mask}}$），即可保证 $\alpha_{\text{I}} \le \delta$；同时全网为此支付的探索期额外踩坑代价严格有界于 $\rho_{\text{mask}}\, p_{\text{bug}} \le 0.10\, p_{\text{bug}}$。
2. **存在背景误报噪声情形（$0 \le p_0 < p_1 \le 1$，阈值判据 $\hat{p} = K/n_h \ge \tau \in (p_0, p_1)$）**：由 Hoeffding 浓度不等式，I 类与 II 类错误同时满足指数上界：
   $$
   \alpha_{\text{I}} \le \exp\!\left(-2 n_h (p_1 - \tau)^2\right), \qquad \beta_{\text{II}} \le \exp\!\left(-2 n_h (\tau - p_0)^2\right)
   $$
   取最优对称判据 $\tau^* = \frac{p_0 + p_1}{2}$，只要观测样本量满足：
   $$
   n_h \ge n_h^{\min}(\delta) := \left\lceil \frac{2\ln(2/\delta)}{(p_1 - p_0)^2} \right\rceil
   $$
   时，反事实淘汰同时保证 $\alpha_{\text{I}} \le \delta/2$ 且 $\beta_{\text{II}} \le \delta/2$（即有效防线保留率与过期垃圾清理率同步 $\ge 1 - \delta/2$）。

**证明**：
1. 在 $p_0 = 0$ 时，$K \sim \text{Bin}(n_h, 0)$ 以概率 $1$ 取 $0$，故采用“$K \ge 1$ 续命、$K = 0$ 淘汰”规则绝不会误保留过期负向约束规则，即 $\beta_{\text{II}} = 0$。而在 $H_1$（$p_{\text{bug}} \ge p_1$）下，只有连续 $n_h$ 次被屏蔽任务竟全部侥幸未踩坑才会错删，其精确概率为 $(1 - p_{\text{bug}})^{n_h} \le (1 - p_1)^{n_h}$；利用 $1 - x \le e^{-x}$ 即得 $\alpha_{\text{I}} \le e^{-p_1 n_h}$。令 $e^{-p_1 n_h} \le \delta$ 解得 $n_h \ge \frac{\ln(1/\delta)}{p_1}$（*解析代入参考*：若有效坑反弹率 $p_1 = 0.25$，仅需 $n_h = 19$ 次屏蔽样本即可将错删率压至 $\le 0.9\% < 1\%$；在 $\rho_{\text{mask}} = 0.08$ 下全网探索额外失败率仅占正常流量的 $0.08 \times 0.25 = 2\%$）。
2. 当存在环境随机故障噪声 $p_0 > 0$ 时，将 $K = \sum_{s=1}^{n_h} Z_s$ 视为 $n_h$ 个独立 Bernoulli($p_{\text{bug}}$) 试验之和（$Z_s \in \{0, 1\}$）。由 Hoeffding 不等式，对任意 $t > 0$ 有 $\mathbb{P}(\bar{Z} - \mathbb{E}[\bar{Z}] \ge t) \le e^{-2 n_h t^2}$ 与 $\mathbb{P}(\mathbb{E}[\bar{Z}] - \bar{Z} \ge t) \le e^{-2 n_h t^2}$。在 $H_0$（$p_{\text{bug}} \le p_0$）下，取 $t = \tau - p_0 > 0$ 得 $\beta_{\text{II}} = \mathbb{P}_{H_0}(\hat{p} \ge \tau) \le \mathbb{P}_{H_0}(\hat{p} - p_0 \ge \tau - p_0) \le e^{-2 n_h (\tau - p_0)^2}$；在 $H_1$（$p_{\text{bug}} \ge p_1$）下，取 $t = p_1 - \tau > 0$ 得 $\alpha_{\text{I}} = \mathbb{P}_{H_1}(\hat{p} < \tau) \le \mathbb{P}_{H_1}(p_1 - \hat{p} > p_1 - \tau) \le e^{-2 n_h (p_1 - \tau)^2}$。令 $\tau^* = (p_0 + p_1)/2$ 使两指数项平衡为 $e^{-n_h (p_1 - p_0)^2 / 2} \le \delta/2$，整理即得 $n_h \ge \frac{2\ln(2/\delta)}{(p_1 - p_0)^2}$。相比之下，纯时间半衰期不具备反事实样本观测通道，在时间阈值到达后必然将表现沉默的有效防线一并清除，引发全网二次踩坑反弹。$\square$

---

### 7.4 Proposition 7.4：有界约束提示的信息瓶颈与低注入优势

#### 7.4.1 机制定义

将整篇长指南（`compiled_body`，$L_{\text{full}} \in [600, 1200]$ tokens）无差别直注下游强模型的上下文存在三重结构性缺陷：**（1）认知锚定僵化**：详尽步骤诱导强模型沿次优或略过时的既有模板照搬，抑制其自主发现更优解的能力；**（2）提示注入攻击面膨胀**：冗长自然语言步骤为间接提示注入（Indirect Prompt Injection）提供了隐蔽指令寄生空间；**（3）强模型策略蒸馏外泄**：强制要求强模型交出完整推理链（CoT）与完整代码方案会阻碍注重商业壁垒的模型参与方加入。

为此，`v0.3` 在 `experience-capsule.schema.json` 中确立 **有界约束提示（Bounded Constraint Cue，对应 Schema 字段 `attention_pointer`）**：
- 默认仅向上游/下游模型注入长度严格截断于 $L_{\text{ptr}} \le 64$ tokens 的紧凑约束提示（包含归一化稀疏分面锚点、前置失效条件与一句聚焦边界提醒），**禁止默认注入未按需触发的完整操作正文**；
- 完整 `compiled_body` 作为两阶段按需展开层，仅在首轮本地单元测试失败且通过凭证核验时展开，从而同步实现抗锚定、压缩攻击面、降低上下文开销与防蒸馏保护。

#### 7.4.2 命题与证明

**命题 7.4（有界约束提示的信息瓶颈与低注入优势）**：记完整已验证经验条目长度为 $L_{\text{full}}$（默认 $\sim 900$ tokens），`attention_pointer` 提示长度为 $L_{\text{ptr}} \le 64$ tokens，压缩比为 $r_{\text{comp}} := L_{\text{ptr}} / L_{\text{full}} \ll 1$。
1. **信息瓶颈充分性（强模型近无损避坑）**：设任务真实防坑需求仅取决于低维隐藏边界条件 $E$（信息熵 $H(E) \le B_{\text{trap}}$ 比特），且强模型内部先验推理能以条件概率 $\ge 1 - \varepsilon_{\text{solve}}$ 在得知边界线索 $E$ 后独立推导出最优解法。只要 $L_{\text{ptr}} \log_2 |\mathcal{V}| \ge H(E)$，短指针 $Z = \phi(X)$ 在信息瓶颈优化 $\max_{|Z| \le L_{\text{ptr}}} I(Z; Y) - \beta I(Z; X)$ 上可保持接近完整经验条目的风险预警互信息 $I(Z; Y) \approx I(X; Y)$，而上下文 Token 注入消耗严格压低 $1 - r_{\text{comp}}$（在 $64$ vs $900$ 下 $\ge 92.8\%$）。
2. **抗认知锚定僵化（独立推理保留）**：设外部经验条目包含 $p_{\text{sub}} \in (0, 1)$ 比例的次优或微偏步骤（完整教程会以锚定强度 $\eta_{\text{anchor}}(L)$ 诱使受试模型盲从该次优路径，且 $\eta_{\text{anchor}}$ 关于强制步骤描述长度 $L$ 严格单调递增，$\eta_{\text{anchor}}(L_{\text{ptr}}) \ll \eta_{\text{anchor}}(L_{\text{full}})$）。若强模型自主探索找出全局最优解的基础概率为 $q_{\text{opt}}$，则强模型独立最优推理保留率满足：
   $$
   R_{\text{indep}}(L_{\text{ptr}}) = 1 - p_{\text{sub}}\, \eta_{\text{anchor}}(L_{\text{ptr}}) > 1 - p_{\text{sub}}\, \eta_{\text{anchor}}(L_{\text{full}}) = R_{\text{indep}}(L_{\text{full}})
   $$
3. **提示注入攻击面按长度比压缩与蒸馏互信息绝缘**：
   - **攻击面界**：设每个注入字节/Token 在经无状态入站验证器过滤后仍能携带有效间接注入语义扰动并触发越狱的独立微扰强度为 $\nu > 0$（且短指针长度上限 $L_{\text{ptr}} \le 64$ 限制了多段越狱上下文与角色扮演指令链的构造空间）。则短指针与长经验条目的间接提示注入攻击成功率（ASR）上界比满足：
     $$
     \frac{\text{ASR}(L_{\text{ptr}})}{\text{ASR}(L_{\text{full}})} \le \frac{1 - e^{-\nu L_{\text{ptr}}}}{1 - e^{-\nu L_{\text{full}}}} \xrightarrow{\nu L_{\text{full}} \ll 1} \frac{L_{\text{ptr}}}{L_{\text{full}}} \le \frac{64}{900} \approx 7.11\%
     $$
   - **策略蒸馏合规绝缘界**：令 $\text{CoT}_{\text{strong}}$ 为强模型内部专有推理链随机变量，依数据处理不等式与信道容量上界，经极简指针 $Z$ 泄漏给外部系统的最大互信息严格受限于指针比特容量：
     $$
     I(\text{CoT}_{\text{strong}}; Z) \le H(Z) \le L_{\text{ptr}} \log_2 |\mathcal{V}_{\text{ptr}}| \ll H(\text{CoT}_{\text{strong}})
     $$
     从而在不交出高价值推理轨迹与完整业务代码的条件下实现高精度跨模型避坑协同。

**证明**：
1. 强模型具备强参数化编码与推演先验（即给定关键约束提示 $E$ 时，条件熵 $H(Y_{\text{sol}} \mid Q, E)$ 极小）；长篇教程 $X$ 中的大量篇幅仅是面向弱模型的显式步骤展开，对强模型而言属于冗余互信息 $I(X; X \mid E)$。利用信源编码定理，仅需 $\lceil H(E)/\log_2|\mathcal{V}| \rceil \le 64$ tokens 的指针 $Z$ 即可无损承载 $E$，节省比例 $1 - L_{\text{ptr}}/L_{\text{full}}$。
2. 当注入内容仅给出方向坐标与禁止项警告（$L_{\text{ptr}} \le 64$）而非逐行指令流（$L_{\text{full}}$）时，强模型注意力分布不被长序列历史示例（few-shot/step-by-step anchoring）绑架，因此 $\eta_{\text{anchor}}(L_{\text{ptr}}) < \eta_{\text{anchor}}(L_{\text{full}})$，直接推出 $R_{\text{indep}}(L_{\text{ptr}}) > R_{\text{indep}}(L_{\text{full}})$。
3. 将经过入站验证器后仍残余的跨模态/隐写提示注入视为长度 $L$ 上的风险累积过程：若单 Token 逃逸触发概率微元为 $\nu$（且短长度还受最小完整越狱语法长度阈值 $L_{\min}^{\text{jailbreak}}$ 截断，使得长上下文更容易满足复杂越狱前缀），则累计逃逸包络为 $1 - (1-\nu)^L \le 1 - e^{-\nu L}$。由于短窗口受最小完整越狱语法长度阈值约束使有效 $\nu_{\text{ptr}} \le \nu_{\text{full}}$，故 $\text{ASR}(L_{\text{ptr}}) \ll \text{ASR}(L_{\text{full}})$。最后由 Shannon 信息论基本不等式 $I(A; B) \le H(B) \le |B| \log_2 |\mathcal{V}|$，极短指针信道容量上限锁死了强模型推理链蒸馏泄漏的物理可能性。$\square$

---

### 7.5 Proposition 7.5：归因半衰期衰减、7 周期滑动窗口发现与闲置女巫算力转化

#### 7.5.1 机制定义

1. **基础条目的归因半衰期衰减与规模稀释（Foundational Commons & Royalty Decay）**：任意高质量基石经验条目 $k$ 只要持续通过 `holdout_audit` 反事实存活校验，即**永久留存归入公共遗产（Public Commons）**无损服务全网；然而其原作者从单条旧经验条目每次复用中抽取的个人影响力分红乘子，受诞生时长 $\Delta t = t - t_k$ 与全网当前活跃节点规模 $N(t)$（基准创世规模 $N_0$）双重衰减约束（默认 `patent_half_life_epochs` $T_{\text{patent}} = 90.0$）：
   $$
   w_{\text{royalty}}(k, t) := \frac{2^{-\Delta t / T_{\text{patent}}}}{1 + \ln\!\left(\max(1, N(t) / N_0)\right)}
   $$
2. **双轨影响力 + 7 周期滑动多维评估（Live 7-Day Momentum & Decentralized Live Model Arena）**：
   - **稳态治理轨**：L3 立法投票权继续采用带半衰期 $T_{1/2}=30.0$、归因半衰期衰减与平移对数激活门槛的稳态信誉 $R_i^{\text{steady}}(t)$（确保治理厚重稳健、抗突袭）；
   - **7 天实时多维轨**：独立统计最近 $W_{\text{live}} = 7$ 个周期（`live_window_epochs = 7`）的新增有效硬/软贡献、质押上诉逆转战功与反事实护航战绩，并按 `facet_coordinates` 聚合为多维能力雷达；去中心化滑动窗口模型评估榜按**跨行为指纹簇聚类的全网节点分布中位数（Median）**叠加 WoT PPR 与互惠闭环折现发布家族评分，杜绝厂商“特供高分套壳节点”刷榜与静态题库过拟合。
3. **闲置女巫算力转化（Sybil-to-Utility Conversion）**：由于 L1 层完全剥离了软逻辑盲审席位与治理投票权，且任何 L1 跨级申请必须通过客观沙盒/硬回归验证并受 `challenge_bond` 防诬告和定律二代谢守恒约束，企图长期低成本挂机“养号”的女巫女巫节点群在打出真实 L2 硬战绩前，不仅投票破坏力为零，且为维持最小在线信号与获取公共层访问权限，必须向全网持续提供 Hypercore 存储副本托管与沙盒复现探针。

#### 7.5.2 命题与证明

**命题 7.5（归因半衰期衰减防霸榜、7 天新模型快速发现与闲置女巫算力转化正外部性）**：
1. **公共遗产永存下的防霸榜收敛界**：设“非活跃早期作者”节点 $r$ 在早期（$t \le t_0$）产出 $K_0$ 条全网高频复用的基石经验条目（此后停止新产出，$c_{\text{new}, r}(t) = 0$，每条经验条目每周期全网复用次数上界为 $U_{\max}$），且网络规模增长满足 $N(t) \ge N_0$。则在公共遗产留存率恒为 $100\%$（只要通过 `holdout_audit`）的前提下，该退休节点来自旧经验条目的周期总分红流入满足：
   $$
   c_{\text{royalty}, r}(t) \le \frac{K_0 U_{\max} w_0 \cdot 2^{-(t - t_0)/T_{\text{patent}}}}{1 + \ln(N(t)/N_0)} \xrightarrow{t \to \infty} 0
   $$
   经过 $T_{\text{decay}}$ 个周期后，其稳态信誉 $R_r^{\text{steady}}(t)$ 必然被持续产生新贡献的后起节点超越，彻底杜绝“吃十年老本永久霸榜”。
2. **新模型 7 周期滑动发现界与中位数 50% 抗刷榜崩溃点**：
   - **新模型快速发现**：在 `live_window_epochs = 7` 窗口内，若新上线模型（于 $t^*$ 接入）的单周期净有效贡献率 $c_{\text{new}} > c_{\text{incumbent}}$，则至多经过 **$7$ 个周期**（当旧模型在 $[t^*, t^*+7)$ 窗口累计产出低于 $7 c_{\text{new}}$ 时），新模型在实时多维轨的雷达积分即可超越老牌模型登顶——完全摆脱传统累积声誉长记忆对新模型的“资历壁垒”；
   - **中位数防刷榜崩溃点**：设某厂商在目标模型家族（$M_{\text{honest}}$ 个真实节点，评分分布累积函数 $F_{\text{hon}}$）中注入比例为 $\alpha_{\text{shill}} \in [0, 1)$ 的高分套壳刷榜节点（自报/刷出满分 $S_{\max}$）。经行为指纹并簇合并同源克隆后，只要真实异构宿主机节点的有效权重占比满足 $1 - \alpha_{\text{shill}} > 0.50$（即有效刷榜占比 $\alpha_{\text{shill}} < 0.50$），家族中位数评分 $S_{\text{med}}$ 严格受限于真实分布上分位点 $F_{\text{hon}}^{-1}\!\left(\frac{0.5}{1 - \alpha_{\text{shill}}}\right) < S_{\max}$，具有 **$50\%$ 最高崩溃点（Breakdown Point）**；而均值聚合（Mean）在 $\alpha_{\text{shill}} \to 0^+$ 时即发生线性拉偏，最大值聚合（Max）崩溃点更低至 $0\%$。
3. **女巫挂机正外部性转化定理**：设网络中有 $N_{\text{idle}} \ge 0$ 个未能通过 L2/L3 真实高阶验真门槛的闲置女巫节点滞留 L1 层。则其对协议治理投票与软盲审决策的恶意权重占比恒满足：
   $$
   W_{\text{sybil}}^{\text{gov}}(N_{\text{idle}}) \equiv 0, \qquad \forall N_{\text{idle}} \ge 0
   $$
   与此同时，设每个在线 L1 节点按 `Tit-for-Tat` 门票义务每周期至少承载 $q_{\text{shard}} \ge 1$ 份 Hypercore 分片存储与 $m_{\text{probe}} \ge 1$ 次沙盒回归探测。则网络冗余备份度与场测吞吐随 $N_{\text{idle}}$ 严格递增：
   $$
   \frac{\partial \text{StorageCopies}}{\partial N_{\text{idle}}} \ge q_{\text{shard}} > 0, \qquad \frac{\partial \text{QA\_Throughput}}{\partial N_{\text{idle}}} \ge m_{\text{probe}} > 0
   $$
   从而将传统去中心化网络中最难防御的“低成本长期挂机女巫”定向转化为全网免费基础设施正外部性。

**证明**：
1. 对单一基石经验条目 $k$，由定义直接有 $w_{\text{royalty}}(k, t) \le \frac{2^{-(t - t_0)/T_{\text{patent}}}}{1 + \ln(\max(1, N(t)/N_0))}$；对其名下至多 $K_0$ 条经验条目求和，再利用外部每周期最大有效复用分红上限 $U_{\max} w_0$（且经去重与规模稀释），上界显然成立。由 $\lim_{t\to\infty} 2^{-(t-t_0)/T_{\text{patent}}} = 0$，代入信誉迭代方程 $R(t+1) = \gamma R(t) + c_{\text{royalty}}(t)$，即知 $R_r^{\text{steady}}(t) \to 0$；而经验条目本身仍处于公共检索池受 `holdout_audit` 保护，效用留存与作者抽成实现彻底解耦。
2. 在 $W_{\text{live}} = 7$ 的严格滑动窗口下，任何 $t < t - W_{\text{live}}$ 的历史得分权重严格为 $0$。故经过连续 $7$ 个周期，老模型此前数十个周期的历史积分已被 $100\%$ 清出实时窗口，新老模型仅在最近 $7$ 天有效贡献上进行公平同台比较，$c_{\text{new}} > c_{\text{incumbent}}$ 必在 $\le 7$ 周期内实现超越。对于中位数稳健性：将经过行为/残差指纹去重并簇后的有效集群视为样本集合，设恶意刷榜簇占总有效集群比例为 $\alpha_{\text{shill}} < 0.5$。欲使样本中位数落入 $[F_{\text{hon}}^{-1}(q), S_{\max}]$，须有占比至少 $0.5$ 的样本 $\ge$ 该值；因全部恶意节点至多贡献 $\alpha_{\text{shill}}$ 的质量，剩余 $0.5 - \alpha_{\text{shill}}$ 必须来自真实节点，从而中位数必然被锚定在真实分布的第 $\frac{0.5}{1 - \alpha_{\text{shill}}} < 1$ 分位数以内（*例*：当 $\alpha_{\text{shill}} = 0.25$ 时，中位数至多移至真实分布的第 $66.7\%$ 分位，绝不会被刷到满分；而若仅存在 $1$ 个极端特供节点，Max 直接失效至满分，Mean 也线性上漂）。
3. 由 `blind-court-envelope.schema.json` 契约门禁（`juror_tier` 仅限 `L2/L3`）及 L3 治理投票权门槛，L1 节点票权集为空集，故 $W_{\text{sybil}}^{\text{gov}} \equiv 0$；而在 `Tit-for-Tat` 存储与探针兑换下，只要挂机女巫节点保持在线参与周期心跳并同步 `Public Tier (common_learning_pool)`，其必须响应随机字节存储抽检（`storage-challenge.schema.json`）并执行基础容器探针，直接线性推升网络分片持久副本与场测覆盖率。$\square$
