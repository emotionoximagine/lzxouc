// 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
/**
 * 行情 K 线周期契约（GET /market/candles/{symbol}?period=…）。
 * 从 hooks/useCandles 下沉到 domain：页面、卡片与钩子只依赖领域常量，
 * 不再经由 shell/AppShell 或 hooks 互相引用（消除 KLineCard/InvestmentPage 文件环）。
 */
export type CandlePeriod = "day" | "week" | "month";

export const CANDLE_TIMEFRAME: Record<CandlePeriod, string> = {
  day: "1d",
  week: "1w",
  month: "1mo",
};
