// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
/**
 * 战法雷达领域数据形状与展示常量（与 Core /tactics/* 同源）。
 * 分层解耦：自 routes/TacticsPage.tsx 原样迁出，供 hooks/useTactics 与页面共同依赖，
 * 避免钩子反向 import 页面（数据形状改动不再牵动页面入口）。
 */
/* ---------- 数据形状（与 Core /tactics/* 同源） ---------- */

export interface TacticMeta {
  id: string;
  name: string;
  direction: "bullish" | "bearish" | "neutral";
  description: string;
  /** 战法分类：均线 / 动能 / 量价形态 / 趋势结构 / 短线情绪（近似）。 */
  category?: string;
  /* —— v27 信号语义（方案 §4.2）：让「什么算确认 / 什么算失效」在界面上可见 —— */
  /** 族（= category 的对等别名，后端显式回传，避免前端各写一套映射）。 */
  family?: string;
  /** 同一形态多少根 K 线内视为「同一次触发」。 */
  cooldown_bars?: number;
  /** 什么算被后续行情确认。 */
  confirmation_rule?: string;
  /** 什么条件下该信号作废。 */
  invalidation_rule?: string;
  weight?: number;
  min_bars?: number;
}

/** 战法分类顺序与中文名（后端 category 字段）。 */
export const TACTIC_CATEGORY_LABEL: Record<string, string> = {
  ma: "均线",
  momentum: "动能",
  volume_price: "量价形态",
  structure: "趋势结构",
  sentiment: "短线情绪（近似）",
};

export interface TacticSignal {
  tactic_id: string;
  tactic_name: string;
  direction: "bullish" | "bearish" | "neutral";
  detail: string;
  date: string;
}

export interface TacticIndicators {
  close: number | null;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
  macd_dif: number | null;
  macd_dea: number | null;
  kdj_k: number | null;
  kdj_d: number | null;
  kdj_j: number | null;
  rsi14: number | null;
  volume: number | null;
  volume_ma20: number | null;
}

export interface TacticBar {
  time: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

/* —— v24 战法质量分（Core tactics_score，与后端字段逐字对齐） —— */

/** 评分分项（全部可复算）：多空基础分 + 跨类共振 − 多空对冲 + v2 量价/位置/板块。 */
export interface ScoreParts {
  bullish: number;
  bearish: number;
  neutral: number;
  resonance: number;
  conflict: number;
  raw: number;
  norm_scale: number;
  /* —— v2 新增（可能缺失：旧数据或旧 Core 需如实降级，不得臆造）—— */
  /** 量能确认：占优方向最强信号当日的量比换算的加成（≤2.0）。 */
  volume_bonus?: number;
  /** 位置加成：低位 +1.5、高位 −1.0（区间位置 ≤0.5 / ≥0.9）。 */
  position_bonus?: number;
  /** 板块共振加成（≤3.0）：仅板块扫描且方向一致时非零。 */
  sector_bonus?: number;
  /** bonus 缩放系数 = 占优方向计分信号的最大新鲜度；无新鲜信号则 bonus 趋近 0。 */
  bonus_scale?: number;
  /** 饱和曲线尺度：分数 = 100 ×（1 − e^(−raw / 尺度)），100 是渐近上限。 */
  saturation_scale?: number;
}

/** 逐条命中明细：权重 × 新鲜度 = 贡献，可对照复算总分。 */
export interface HitDetail {
  tactic_id: string;
  tactic_name: string;
  direction: TacticSignal["direction"];
  category: string;
  weight: number;
  date: string;
  age_bars: number;
  freshness: number;
  contribution: number;
  min_bars: number;
  /* —— v2 同族合并 —— */
  /** 是否计入总分（同族只计最高一条，其余 false）。 */
  counted?: boolean;
  /** 被同族合并（命中了但不计分）——UI 需标注，不能让用户以为没命中。 */
  family_merged?: boolean;
  /** 未合并前的原始贡献（保留可复算性）。 */
  raw_contribution?: number;
  /* —— v27 信号语义（方案 §4.2）：触发价 + 失效/确认条件，可直接在图上核对 —— */
  /** 触发价（信号当日收盘，展示精度 2 位）；null = 该信号未带价位。 */
  trigger_price?: number | null;
  /** 同一形态多少根 K 线内视为同一次触发。 */
  cooldown_bars?: number;
  confirmation_rule?: string;
  invalidation_rule?: string;
  /* —— v28 信号状态机（二次方案 §3.2）：确定性四态，不由模型判断 —— */
  /** new=触发于最新一根尚无后续观察；pending=未确认也未失效；confirmed=站稳且量能未萎缩；invalidated=跌回触发日平台且放量。 */
  signal_state?: SignalState;
  signal_state_label?: string;
  /** 完整判定细节（观察根数 / 原因），用作悬浮说明。 */
  signal_state_detail?: SignalStateDetail;
}

/** v28 信号四态（与后端 tactics_score.SIGNAL_STATE_VERSION 同源）。 */
export type SignalState = "new" | "pending" | "confirmed" | "invalidated" | string;

/** v28 状态判定明细（全部可复算；缺 volume 时量能条件按不可判定处理 → 保守不给 confirmed）。 */
export interface SignalStateDetail {
  state: SignalState;
  label: string;
  reason: string;
  /** v29：该状态对应的触发日——前端据此把状态挂到「该战法最近一次触发」那条信号上，不误标历史信号。 */
  signal_date?: string;
  observed_bars: number;
  window_bars: number;
  min_bars: number;
  volume_ratio_threshold: number;
  invalidation_volume_ratio: number;
  version: string;
}

export const SIGNAL_STATE_LABEL: Record<string, string> = {
  new: "新触发",
  pending: "待确认",
  confirmed: "已确认",
  invalidated: "已失效",
};

/** 状态 → 展示色调（§五 战法雷达颜色联动 2026-09-13：与研报同一「信息状态」语义——
 *  新触发=靛蓝、待确认=琥珀、已确认=青绿、已失效=珊瑚红；不使用单一涨跌颜色，
 *  行情红涨绿跌只在行情数字处使用，两者并存但不互代）。 */
export const SIGNAL_STATE_TONE: Record<string, string> = {
  new: "blue",
  pending: "warn",
  confirmed: "mint",
  invalidated: "coral",
};

/** v27 数据质量标记（方案 §4.4）：分数该不该被信任，与分数本身同等重要。 */
export interface DataQuality {
  bars_count: number;
  /** 命中战法中最大的 min_bars（样本门槛）。 */
  required_bars: number;
  sample_sufficient: boolean;
  insufficient_tactics: string[];
  latest_bar_date: string;
  /** 近 60 根里缺失或不可解析的 OHLCV 字段。 */
  missing_fields: string[];
  level: "ok" | "thin" | "insufficient";
}

export const DATA_QUALITY_LABEL: Record<DataQuality["level"], string> = {
  ok: "数据充足",
  thin: "样本偏薄",
  insufficient: "样本不足",
};

/** 方向偏向：bullish/bearish 为占优方向，neutral 为无方向信号，conflict 为多空同时存在。 */
export type DirectionBias = "bullish" | "bearish" | "neutral" | "conflict";

export interface TacticScore {
  tactic_score: number;
  score_parts: ScoreParts;
  direction_bias: DirectionBias;
  hit_tactics: string[];
  hit_detail: HitDetail[];
  /** K 线根数不足该战法自身最小样本的战法 id（如实标注，不参与扣分）。 */
  insufficient_tactics: string[];
  weight_version: string;
  /** 新鲜度半衰期（K 线根数）：信号每老这么多根，贡献折半。分数因此与窗口长度无关。 */
  freshness_half_life_bars: number;
  /** 参与计算的 K 线总根数。 */
  bars_count: number;
  /** 命中窗口：只决定「哪些信号还算数」，不参与归一化。 */
  signal_window_from: string | null;
  signal_window_bars: number;
  /* —— v2 —— */
  /** 评分公式版本（v1 = 线性截断会贴顶，v2 = 饱和曲线）。 */
  score_formula_version?: string;
  /** v2：实际参与计分的战法（hit_tactics 含被同族合并的项，此项不含）。 */
  counted_tactics?: string[];
  /** v2：占优方向最强信号当日的量比（vs 近 20 根均量）。 */
  volume_ratio?: number | null;
  /** v2：最新收盘在近 N 根区间的位置（0=最低，1=最高）。 */
  position?: number | null;
  /** v2：被同族合并的族（如 ma）。 */
  merged_families?: string[];
  /* —— v27 排序口径公开（方案 §4.1/§4.4）—— */
  /** 图形证据强度（= tactic_score 的显式命名，与后验指标并列展示）。 */
  signal_score?: number;
  /** 历史超额：后验链路（第二期）指标，本期恒为 null —— 不用 0 冒充。 */
  historical_edge?: number | null;
  historical_edge_note?: string;
  final_rank_score?: number;
  rank_score_note?: string;
  /** 数据质量：样本充足度 / 最新 K 线日期 / 缺失字段。 */
  data_quality?: DataQuality;
  /** 最近一条**计分**信号的日期（而非窗口下界）。 */
  latest_signal_date?: string;
  latest_signal_age_bars?: number | null;
  tactic_semantics_version?: string;
  /* —— v28 质量闸门 + 信号状态机（二次方案 §3.2/§3.6）—— */
  /** 综合分 = 图形分 × 数据质量因子（后验不可用则不参与，见 rank_score_note）。 */
  rank_score?: number;
  /** 是否允许进入默认榜单（false = 被 §3.6 硬门挡下，原因见 gating_reasons）。 */
  eligible?: boolean;
  /** K 线字段缺失 / 日期异常等硬性不可排名标记。 */
  hard_blocked?: boolean;
  /** 被挡下 / 移出默认榜单的可读原因（空数组 = 无）。 */
  gating_reasons?: string[];
  /** 方向展示文本（多空并存时后端直接给「冲突」，前端不再自行拼词）。 */
  direction_display?: string;
  /** 板块共振：available=false 时说明原因（不可用 ≠ 0 分）。 */
  sector_resonance?: { available: boolean; reason?: string; ratio?: number; bonus?: number };
  /** 后验因子显式声明（本期 unavailable，不用 0/1 冒充）。 */
  posterior?: { available: boolean; note: string };
  /** 逐战法信号状态（tactic_id → 判定明细）。 */
  signal_states?: Record<string, SignalStateDetail>;
  /** 主信号（占优方向贡献最高者）的状态。 */
  primary_signal_state?: SignalStateDetail;
  signal_state_version?: string;
  /** 同战法被冷却窗口合并掉的信号条数（如实标注，不悄悄丢）。 */
  cooldown_merged?: Record<string, number>;
}
export const BIAS_LABEL: Record<DirectionBias, string> = {
  bullish: "偏多",
  bearish: "偏空",
  neutral: "中性",
  conflict: "多空冲突",
};

export interface ScanRow {
  /** 后端选出的主信号；旧数据缺失时不在前端重选。 */
  primary_tactic_id?: string | null;
  symbol: string;
  name: string;
  ok: boolean;
  error?: string;
  provider?: string;
  hit_tactics: string[];
  latest_signals: TacticSignal[];
  indicators?: TacticIndicators;
  bars_count?: number;
  /** mode=all 快照趋势预筛分（0-100）：涨幅 40 + 换手 30 + 成交额分位 30；仅作候选粗筛参考。 */
  trend_score?: number;
  trend_parts?: { cp: number; tr: number; amt: number };
  /* v24 质量分（ok=true 时由后端给出；旧数据可能缺失，缺失时如实降级显示） */
  tactic_score?: number;
  score_parts?: ScoreParts;
  direction_bias?: DirectionBias;
  hit_detail?: HitDetail[];
  insufficient_tactics?: string[];
  /** 命中窗口下界（bars[-recent_bars] 的日期）；null = 窗口未知。 */
  signal_window_from?: string | null;
  signal_window_bars?: number;
  /* —— v2 评分 —— */
  score_formula_version?: string;
  counted_tactics?: string[];
  volume_ratio?: number | null;
  position?: number | null;
  merged_families?: string[];
  /** 板块归属（仅 mode=sectors 扫描有）。 */
  sector_code?: string;
  sector_name?: string;
  /* —— v27 排序口径公开（与 TacticScore 同源）—— */
  signal_score?: number;
  historical_edge?: number | null;
  final_rank_score?: number;
  data_quality?: DataQuality;
  latest_signal_date?: string;
  latest_signal_age_bars?: number | null;
  tactic_semantics_version?: string;
  /* —— v28 质量闸门 + 信号状态机（与 TacticScore 同源；旧数据缺失时如实降级不渲染）—— */
  rank_score?: number;
  eligible?: boolean;
  hard_blocked?: boolean;
  gating_reasons?: string[];
  direction_display?: string;
  sector_resonance?: { available: boolean; reason?: string; ratio?: number; bonus?: number };
  posterior?: { available: boolean; note: string };
  signal_states?: Record<string, SignalStateDetail>;
  primary_signal_state?: SignalStateDetail;
  signal_state_version?: string;
  cooldown_merged?: Record<string, number>;
  /* —— JV05：扫描批量去误报（仅在 Jev 可用时由后端写入；关闭时这几个字段不存在）—— */
  /** 语义复核判定：成立 / 存疑 / 不成立；null = 未取得判定。 */
  jev_verdict?: "valid" | "doubtful" | "invalid" | null;
  /** 中文标签（形态成立 / 形态存疑 / 疑似误报 / 未取得判定 / 未送评）。 */
  jev_label?: string;
  /** choice 的置信度；`noul` 无此字段，缺答时为 null。 */
  jev_confidence?: number | null;
  /**
   * `reviewed`（送评且通过）/ `pending_verification`（送评未通过或低置信）/
   * null 或缺失（**根本没送出去评**：分片失败 / 超单轮上限 / 单票超预算）。
   * 后两者必须区分——前者是「模型认为可疑」，后者是「这轮压根没核」。
   */
  jev_review_state?: "reviewed" | "pending_verification" | null;
  /** 人话说明；null 分支必须写明原因。 */
  jev_note?: string;
}

export interface ScanResult {
  results: ScanRow[];
  scanned: number;
  /** v24：命中窗口口径——最近 N 根 K 线（不是最近 N 条信号）。 */
  recent_bars?: number;
  weight_version?: string;
  score_formula_version?: string;
  /** v28：质量闸门版本（§3.6）。 */
  gate_version?: string;
  generated_at: string;
  /** D03：实际耗时（毫秒）；仅任务化的 /tactics/scan-market summary 携带，单票扫描无此字段。 */
  elapsed_ms?: number;
  /* —— JV05（2026-09-22 补接）—— */
  /** 扫描批量语义复核汇总。**日常扫描（观察清单+持仓+手动）同样有**：`/tactics/scan` 走的是
   *  自己的扫描循环（不是 `_scan_run_engine`），真机验证时才发现漏接，已补上。 */
  jev_review?: JevReview;
}

export interface MarketScanResult {
  results: ScanRow[];
  scanned: number;
  boards?: string[];
  mode?: string;
  market_rows?: number;
  complete?: boolean;
  recent_bars?: number;
  weight_version?: string;
  score_formula_version?: string;
  generated_at: string;
  /* —— v26 mode=sectors —— */
  /** 按板块分组的汇总块（含板块共振信息）。 */
  sectors?: SectorBlock[];
  /** 本轮是否启用了板块共振加分。 */
  sector_resonance?: boolean;
  /* —— D03（桌面端升级路线图 2026-09-18）—— */
  /** 实际耗时（毫秒，含礼貌间隔）。 */
  elapsed_ms?: number;
  /** 失败票清单（逐票 symbol/name/error），供任务详情展示失败原因分布。 */
  failures?: Array<{ symbol: string; name: string; error: string }>;
  /** v28：质量闸门版本（§3.6）。 */
  gate_version?: string;
  /* —— JV05（2026-09-21）：扫描批量语义复核汇总（仅 Jev 可用时 enabled=true）—— */
  jev_review?: JevReview;
}

/**
 * JV05：扫描批量去误报的汇总块。
 *
 * `enabled=false` 表示整层没跑（Jev 未启用或出网总闸关闭）——界面据此**不渲染任何复核信息**，
 * 与接入前逐字节一致。`enabled=true` 时三种「没标注」必须分开显示：
 * `reviewed` 已复核通过 / `pending` 送评未通过（或低置信）/ `unannotated` **根本没送出去评**。
 */
export interface JevReview {
  enabled: boolean;
  /** 响应回的真实模型版本号（多分片不同版本用 `/` 连接）。 */
  model?: string | null;
  total: number;
  reviewed: number;
  pending: number;
  /** 没送出去评的票数（分片失败 / 超单轮上限 / 单票超预算）——**不是**「通过」。 */
  unannotated: number;
  verdicts: { valid: number; doubtful: number; invalid: number };
  /** 被分片策略跳过的票及原因（逐票如实标注，不静默丢）。 */
  skipped: Array<{ symbol: string; reason: string; note: string }>;
  shards?: number;
  /** 复核段耗时（毫秒）；与 `elapsed_ms`（扫描段）分开，便于判断是哪一段慢。 */
  elapsed_ms?: number;
  note: string;
}

/* ---------- v26 行业板块（GET /tactics/sectors 与 mode=sectors 结果） ---------- */

/** 行业板块选项（新浪行业分类，按当日涨跌幅降序）。 */
export interface SectorMeta {
  code: string;
  name: string;
  member_count?: number;
  avg_price?: number | null;
  change_pct?: number | null;
  amount?: number | null;
  leader_symbol?: string;
  leader_name?: string;
  leader_change_pct?: number | null;
}

/** 板块内横截面共振上下文（同向占比达阈值才产出）。 */
export interface SectorResonance {
  direction: DirectionBias;
  ratio: number;
  count: number;
  sample: number;
  min_sample: number;
  threshold: number;
}

/** 板块扫描结果里的分组块。 */
export interface SectorBlock {
  code: string;
  name: string;
  ok: boolean;
  error?: string;
  scanned: number;
  failed?: number;
  change_pct?: number | null;
  member_count?: number;
  leader_name?: string;
  leader_symbol?: string;
  bullish_count?: number;
  bearish_count?: number;
  /** 板块共振上下文；null/缺失 = 无方向占优或样本不足（不给任何票加分）。 */
  resonance?: SectorResonance | null;
}

/* ---------- v26 战法 AI 复核（手动触发，落库留痕） ---------- */

/** AI 复核的结构化结论（tactics_ai.normalize_review 输出，字段可能缺失）。 */
export interface AiReviewContent {
  ai_score: number | null;
  verdict: "bullish" | "neutral" | "bearish";
  agreement: "agree" | "partial" | "disagree";
  summary: string;
  strengths: string[];
  concerns: string[];
  fake_breakout_risk: "low" | "medium" | "high";
  key_levels: { support: number | null; resistance: number | null };
  watch_points: string[];
  rule_score_comment: string;
}

/** 落库的复核记录（GET /tactics/ai-reviews 直接返回）。 */
export interface AiReviewRecord {
  review_id: string;
  symbol: string;
  name: string;
  /** 形如「方案名／模型名」。 */
  model: string;
  /** 规则分（确定性排序依据，与 AI 分并列不互相覆盖）。 */
  rule_score: number | null;
  ai_score: number | null;
  verdict: string;
  agreement: string;
  summary: string;
  payload: {
    review: AiReviewContent;
    rule_score?: TacticScore;
    provider?: string;
    latency_ms?: number;
    prompt_version?: string;
    score_formula_version?: string;
    sector?: SectorMeta | null;
    question?: string;
    bars_count?: number;
    /** JV03：Jev 判定层的原始值（未启用 Jev 时为 null）。原始分与等级数都要留痕，
     * 否则事后无法复核「这个展示分是按几级 rubric 算出来的」。 */
    judgement?: {
      ai_score: number | null;
      ai_score_raw: number | null;
      ai_score_levels: number;
      agreement: string;
      fake_breakout_risk: string;
      confidence: number | null;
      noul_value: number | null;
      noul_verdict: string | null;
    } | null;
    /** JV03：Jev 调用元信息（响应版本号、延迟、token）；未参与为 null。 */
    jev?: {
      model: string;
      requested_model: string;
      latency_ms: number;
      input_tokens: number | null;
      output_tokens: number | null;
      schema_version: string;
      question_schema_version: string;
    } | null;
    /** Jev 未参与的原因（未启用 / 不可用回落 chat）。 */
    jev_note?: string;
    /** 叙述层状态：ok / unparsable / model_unavailable / no_profile / error。 */
    narrative_status?: string;
    narrative_error?: string;
    narrative_model?: string;
  };
  /** JV03：判定层来源（jev / chat）；JV03 之前的旧记录为空串。 */
  engine?: string;
  /** JV03：认同度那题的 confidence（`noul` 题没有 confidence，见契约 C1）。 */
  confidence?: number | null;
  ai_score_raw?: number | null;
  created_at: string;
}

export const MARKET_BOARD_LABEL: Record<string, string> = {
  turnover: "成交额榜",
  gainers: "涨幅榜",
  losers: "跌幅榜",
  turnover_rate: "换手榜",
};

export interface WatchEntry {
  symbol: string;
  name: string;
  note: string;
  created_at: string;
  updated_at: string;
}

export interface NoteEntry {
  note_id: string;
  symbol: string;
  content: string;
  created_at: string;
}

export interface SignalsResult {
  symbol: string;
  provider: string;
  generated_at: string;
  bars: TacticBar[];
  sufficient: boolean;
  bars_count: number;
  indicators: TacticIndicators;
  signals: TacticSignal[];
  /** v24：本票整段 K 线的质量分（horizon = 全部 K 线），解释「形态强度与新鲜度」。 */
  score?: TacticScore;
}
