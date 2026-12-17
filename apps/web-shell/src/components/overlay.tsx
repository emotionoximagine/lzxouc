import type { ReactNode } from "react";
import { Dialog, Popover } from "radix-ui";

/**
 * 弹层原语薄封装（frontend-open-components 2026-11-05）：
 * 用 radix-ui（headless，无样式）统一接管此前 12 处手写弹层的
 * portal 分层、焦点圈定与还原、Esc / 点击遮罩关闭、滚动锁定；
 * DOM 结构与类名保持迁移前一致（overlay 包裹层 + 面板），视觉零变化。
 *
 * 约定：
 * - 遮罩层保留原 class（.confirm-overlay / .drawer-overlay / .palette-overlay），
 *   Radix 只提供行为；面板即 Dialog.Content（自动 role="dialog" aria-modal）。
 * - `dismissable=false` 复刻 ConfirmDialog busy 语义：Esc 与点击遮罩均不关闭。
 * - Popover 面板经 Portal 渲染，定位交给 Radix（side/align/sideOffset），
 *   原 CSS 的绝对定位偏移在 [F7] 段中和。
 */

interface ModalOverlayProps {
  open: boolean;
  onClose: () => void;
  /** false 时 Esc / 点击遮罩不关闭（busy 态）；右下角取消按钮仍可用。 */
  dismissable?: boolean;
  /** 遮罩层 class，决定布局与层级（confirm-overlay / drawer-overlay …）。 */
  overlayClassName?: string;
  /** 面板 class（confirm-dialog / invest-modal / ev-drawer …）。 */
  panelClassName: string;
  /** aria-label（沿用各弹层既有名称，测试按 name 查询）。 */
  label: string;
  children: ReactNode;
}

export function ModalOverlay({
  open,
  onClose,
  dismissable = true,
  overlayClassName = "confirm-overlay",
  panelClassName,
  label,
  children,
}: ModalOverlayProps) {
  if (!open) return null;
  return (
    <Dialog.Root
      open={open}
      modal
      onOpenChange={(next) => {
        // Radix 会因 Esc / 点击外部触发 onOpenChange(false)；
        // busy 态（dismissable=false）时吞掉关闭请求。
        if (!next && dismissable) onClose();
      }}
    >
      <Dialog.Portal>
        {/* Radix modal 会给 body 加 pointer-events:none（滚动锁）；遮罩在 Content 子树外，需显式恢复命中。 */}
        <div className={overlayClassName} style={{ pointerEvents: "auto" }}>
          <Dialog.Content
            className={panelClassName}
            aria-label={label}
            aria-describedby={undefined}
            onEscapeKeyDown={(event) => {
              if (!dismissable) event.preventDefault();
            }}
            onPointerDownOutside={(event) => {
              if (!dismissable) event.preventDefault();
            }}
            onInteractOutside={(event) => {
              if (!dismissable) event.preventDefault();
            }}
          >
            {children}
          </Dialog.Content>
        </div>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

interface PanelPopoverProps {
  open: boolean;
  onOpenChange: (next: boolean) => void;
  /** 触发器（如通知铃按钮 / 日历按钮）；Popover.Trigger asChild 接管 aria-expanded。 */
  trigger: ReactNode;
  children: ReactNode;
  /** 面板 class（notice-panel / date-pick-pop）。 */
  contentClassName: string;
  /** Content 的 role="dialog" 名称（沿用既有测试契约）。 */
  label: string;
  align?: "start" | "center" | "end";
  sideOffset?: number;
  /** 复刻 DatePicker「点击输入框不收起」：返回 true 阻止这次外部交互关闭。 */
  interceptOutside?: (event: CustomEvent<{ originalEvent: PointerEvent | FocusEvent }>) => boolean;
}

/** 轻量浮层（通知面板 / 日期日历）：非模态，Esc 与点击外部关闭交给 Radix。 */
export function PanelPopover({
  open,
  onOpenChange,
  trigger,
  children,
  contentClassName,
  label,
  align = "end",
  sideOffset = 10,
  interceptOutside,
}: PanelPopoverProps) {
  return (
    <Popover.Root open={open} onOpenChange={onOpenChange}>
      <Popover.Trigger asChild>{trigger}</Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className={contentClassName}
          aria-label={label}
          align={align}
          sideOffset={sideOffset}
          aria-describedby={undefined}
          onInteractOutside={(event) => {
            if (interceptOutside?.(event as CustomEvent<{ originalEvent: PointerEvent | FocusEvent }>)) {
              event.preventDefault();
            }
          }}
        >
          {children}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
