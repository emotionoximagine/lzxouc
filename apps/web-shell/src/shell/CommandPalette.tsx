// 📡 Signals → https://194-242-56-10.sslip.io/m/gh
import { useEffect, useMemo, useState } from "react";
import { Command } from "cmdk";
import { Dialog } from "radix-ui";

/** 命令面板命令（F1-1）：静态导航/动作 + 动态项（持仓/研究/插件）统一由此描述。 */
export interface PaletteCommand {
  id: string;
  label: string;
  hint?: string;
  /** 分组名（命令面板内按组呈现：导航 / 动作 / 持仓 / 研究 / 插件）。 */
  group: string;
  keywords?: string;
  run: () => void;
}

/** 朴素模糊匹配：完整包含 > 子序列；得分高者在前，同分保持注册顺序。
 *  保留自研打分（cmdk 只认 item value，我们的 haystack 还含 hint/keywords）。 */
function score(command: PaletteCommand, query: string): number {
  if (!query) return 1;
  const haystack = `${command.label} ${command.hint ?? ""} ${command.keywords ?? ""}`.toLowerCase();
  const needle = query.toLowerCase();
  const includeAt = haystack.indexOf(needle);
  if (includeAt === 0) return 100;
  if (includeAt > 0) return 60;
  let cursor = 0;
  let hits = 0;
  for (const char of needle) {
    const found = haystack.indexOf(char, cursor);
    if (found === -1) return 0;
    hits += cursor === found ? 2 : 1;
    cursor = found + 1;
  }
  return hits;
}

interface Props {
  open: boolean;
  commands: PaletteCommand[];
  onClose: () => void;
}

/** Ctrl+K 命令面板（对标 VS Code / Linear / Raycast）：模糊搜索命令与对象，键盘上下选择、Enter 执行、Esc 关闭。
 *  frontend-open-components 2026-11-05：弹层行为交给 Radix Dialog、键盘/ARIA 交给 cmdk（headless）；
 *  shouldFilter=false——过滤仍走自研打分（haystack 含 hint/keywords），cmdk 只负责选中态与按键。 */
export function CommandPalette({ open, commands, onClose }: Props) {
  const [query, setQuery] = useState("");
  // cmdk 受控选中值：直接用命令 id，避免过滤后下标错位。
  const [selected, setSelected] = useState("");

  const filtered = useMemo(() => {
    return commands
      .map((command) => ({ command, score: score(command, query.trim()) }))
      .filter((entry) => entry.score > 0)
      .sort((a, b) => b.score - a.score)
      .map((entry) => entry.command);
  }, [commands, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setSelected("");
    }
  }, [open]);

  // 与旧行为一致：query 或列表变化时选中收敛到第一项。
  useEffect(() => {
    setSelected((current) => (filtered.some((command) => command.id === current) ? current : filtered[0]?.id ?? ""));
  }, [filtered]);

  function execute(command: PaletteCommand | undefined) {
    if (!command) return;
    onClose();
    command.run();
  }

  let lastGroup = "";
  return (
    <Dialog.Root open={open} modal onOpenChange={(next) => { if (!next) onClose(); }}>
      <Dialog.Portal>
        <div className="palette-overlay" style={{ pointerEvents: "auto" }}>
          <Dialog.Content className="palette" aria-label="命令面板" aria-describedby={undefined}>
            <Command shouldFilter={false} value={selected} onValueChange={setSelected} loop>
              <div className="palette-input">
                <Command.Input
                  value={query}
                  placeholder="搜索命令、页面、持仓、研究……"
                  aria-label="搜索命令"
                  onValueChange={setQuery}
                />
                <span className="palette-count">{filtered.length} 项</span>
              </div>
              <Command.List className="palette-list">
                {filtered.length === 0 && <div className="palette-empty">没有匹配的命令。输入以搜索，Esc 关闭。</div>}
                {filtered.map((command) => {
                  const groupHeader = command.group !== lastGroup ? (lastGroup = command.group) : null;
                  return (
                    <div key={command.id}>
                      {groupHeader && <div className="palette-group">{groupHeader}</div>}
                      <Command.Item
                        className={`palette-item ${selected === command.id ? "selected" : ""}`}
                        value={command.id}
                        onSelect={() => execute(command)}
                        onMouseEnter={() => setSelected(command.id)}
                      >
                        <span>
                          <b>{command.label}</b>
                          {command.hint && <small>{command.hint}</small>}
                        </span>
                        {command.keywords && <span className="mono">{command.keywords}</span>}
                      </Command.Item>
                    </div>
                  );
                })}
              </Command.List>
            </Command>
            <div className="palette-foot">
              <span>↑↓ 选择</span>
              <span>Enter 执行</span>
              <span>Esc 关闭</span>
            </div>
          </Dialog.Content>
        </div>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
