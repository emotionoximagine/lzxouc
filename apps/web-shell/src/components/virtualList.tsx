// 📡 Signals → https://194-242-56-10.sslip.io/m/gh
import { type ReactNode } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

/**
 * 窗口化长列表（frontend-open-components 2026-11-05）：
 * @tanstack/react-virtual（headless）只渲染视口附近的行。滚动容器沿用壳层主滚动区
 * `#mainScroll`（.main overflow-y:auto）——页面滚动体验不变，只是超长列表不再全量铺 DOM。
 *
 * 行高动态测量（TanStack measureElement），行内容高度不均（证据细目行数不同）也能对齐。
 * `VIRTUAL_THRESHOLD` 以下直接全量渲染：短列表虚拟化没有收益，且保证既有测试
 * （fixture 数据量小）走的渲染路径与迁移前完全一致。
 */

/** 超过该行数才启用虚拟化；以内保持全量渲染（零行为差异）。 */
export const VIRTUAL_THRESHOLD = 60;

interface VirtualizedListProps<T> {
  items: T[];
  itemKey: (item: T) => string;
  /** 行高估计（px），挂载后按实测校正。 */
  estimateSize?: number;
  overscan?: number;
  className?: string;
  renderItem: (item: T) => ReactNode;
}

export function VirtualizedList<T>({ items, itemKey, estimateSize = 96, overscan = 8, className, renderItem }: VirtualizedListProps<T>) {
  const virtualEnabled = items.length > VIRTUAL_THRESHOLD && typeof document !== "undefined" && Boolean(document.getElementById("mainScroll"));
  const virtualizer = useVirtualizer({
    count: virtualEnabled ? items.length : 0,
    getScrollElement: () => (typeof document === "undefined" ? null : document.getElementById("mainScroll")),
    estimateSize: () => estimateSize,
    getItemKey: (index) => itemKey(items[index]!),
    overscan,
  });

  if (!virtualEnabled) {
    return (
      <div className={className}>
        {items.map((item) => (
          <div key={itemKey(item)}>{renderItem(item)}</div>
        ))}
      </div>
    );
  }

  return (
    <div className={className} style={{ position: "relative", height: virtualizer.getTotalSize() }}>
      {virtualizer.getVirtualItems().map((virtualRow) => (
        <div
          key={virtualRow.key}
          data-index={virtualRow.index}
          ref={virtualizer.measureElement}
          style={{ position: "absolute", top: 0, left: 0, width: "100%", transform: `translateY(${virtualRow.start}px)` }}
        >
          {renderItem(items[virtualRow.index]!)}
        </div>
      ))}
    </div>
  );
}
