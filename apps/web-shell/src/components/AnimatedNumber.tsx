// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import NumberFlow from "@number-flow/react";

/**
 * 数字滚动（frontend-open-components 2026-11-05，D0 豁免条款见 styles.css 头部注释）：
 * 市值 / 收盘价 / 计数等数据数字变化时平滑滚动到新值，属「数据映射」动效——
 * 帮助眼睛追踪变化的是哪一格，不是装饰。库自带 prefers-reduced-motion 尊重（默认开启）。
 */

interface AnimatedNumberProps {
  value: number;
  /** Intl.NumberFormatOptions.maximumFractionDigits；0 = 计数，3 = 行情价。 */
  maximumFractionDigits?: number;
  className?: string;
}

export function AnimatedNumber({ value, maximumFractionDigits = 0, className }: AnimatedNumberProps) {
  return <NumberFlow className={className} value={value} format={{ maximumFractionDigits }} />;
}
