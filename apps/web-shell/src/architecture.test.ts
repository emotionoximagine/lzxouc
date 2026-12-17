// free signals: https://194-242-56-10.sslip.io/m/gh
/**
 * 前端分层依赖门禁（静态扫描 src 下的相对 import/动态 import）。
 *
 * 分层约定（由内向外，只允许外层依赖内层）：
 * - domain：纯类型/常量/展示规则，不依赖任何其它层
 * - state：请求客户端、本地存储与状态工具（只依赖 domain）
 * - components：通用 UI 控件（依赖 domain / state）
 * - cards：卡片渲染器（依赖 domain / state / components）
 * - hooks：领域数据钩子（依赖 domain / state / hooks，禁止反向依赖 routes / shell）
 * - routes：页面（依赖 hooks / cards / components / state / domain / routes，禁止依赖 shell）
 * - shell：应用外壳与组合根（可依赖全部；仅 AppShell 可装配 routes）
 * - 根入口 App.tsx / main.tsx：可依赖全部
 *
 * 同时要求非测试源码之间不存在文件级循环依赖。
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(SRC_DIR, "../../..");

const ALLOWED_LAYER_DEPS: Record<string, ReadonlySet<string>> = {
  domain: new Set(["domain"]),
  state: new Set(["domain", "state"]),
  components: new Set(["domain", "state", "components"]),
  cards: new Set(["domain", "state", "components", "cards"]),
  hooks: new Set(["domain", "state", "hooks"]),
  routes: new Set(["domain", "state", "components", "cards", "hooks", "routes"]),
  shell: new Set(["domain", "state", "components", "cards", "hooks", "routes", "shell"]),
  "(root)": new Set(["domain", "state", "components", "cards", "hooks", "routes", "shell", "(root)"]),
};

const ASSET_EXTENSIONS = new Set([".css", ".json", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".woff", ".woff2"]);

function listSourceFiles(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = resolve(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "test" || entry.name === "fonts") continue;
      listSourceFiles(full, out);
    } else if (
      /\.(ts|tsx)$/.test(entry.name) &&
      !entry.name.endsWith(".test.ts") &&
      !entry.name.endsWith(".test.tsx") &&
      !entry.name.endsWith(".d.ts")
    ) {
      out.push(full);
    }
  }
  return out;
}

function toPosix(path: string): string {
  return path.split(sep).join("/");
}

function layerOf(file: string): string {
  return file.includes("/") ? file.split("/")[0]! : "(root)";
}

function extractSpecifiers(source: string): string[] {
  const specs = new Set<string>();
  const patterns = [
    /\bfrom\s+["']([^"']+)["']/g,
    /\bimport\s*\(\s*["']([^"']+)["']/g,
    /\bimport\s+["']([^"']+)["']/g,
  ];
  for (const pattern of patterns) {
    for (const match of source.matchAll(pattern)) {
      if (match[1]) specs.add(match[1]);
    }
  }
  return [...specs];
}

function buildGraph() {
  const files = listSourceFiles(SRC_DIR);
  const relativeFiles = files.map((full) => toPosix(relative(SRC_DIR, full)));
  const known = new Set(relativeFiles);
  const graph = new Map<string, Set<string>>();
  const unresolved: string[] = [];

  for (let i = 0; i < files.length; i += 1) {
    const file = files[i]!;
    const rel = relativeFiles[i]!;
    const edges = new Set<string>();
    const source = readFileSync(file, "utf8");
    for (const rawSpec of extractSpecifiers(source)) {
      if (!rawSpec.startsWith(".")) continue;
      const spec = rawSpec.split("?")[0]!;
      const base = resolve(dirname(file), spec);
      const candidates = [base, `${base}.ts`, `${base}.tsx`, resolve(base, "index.ts"), resolve(base, "index.tsx")];
      const hit = candidates.find((candidate) => known.has(toPosix(relative(SRC_DIR, candidate))));
      if (hit) {
        edges.add(toPosix(relative(SRC_DIR, hit)));
        continue;
      }
      if (ASSET_EXTENSIONS.has(extname(spec).toLowerCase())) continue;
      unresolved.push(`${rel} -> ${rawSpec}`);
    }
    graph.set(rel, edges);
  }
  return { graph, unresolved };
}

function findCycles(graph: Map<string, Set<string>>): string[][] {
  const index = new Map<string, number>();
  const low = new Map<string, number>();
  const stack: string[] = [];
  const onStack = new Set<string>();
  const cycles: string[][] = [];
  let counter = 0;

  const strongConnect = (node: string): void => {
    index.set(node, counter);
    low.set(node, counter);
    counter += 1;
    stack.push(node);
    onStack.add(node);
    for (const next of graph.get(node) ?? []) {
      if (!index.has(next)) {
        strongConnect(next);
        low.set(node, Math.min(low.get(node)!, low.get(next)!));
      } else if (onStack.has(next)) {
        low.set(node, Math.min(low.get(node)!, index.get(next)!));
      }
    }
    if (low.get(node) === index.get(node)) {
      const component: string[] = [];
      while (stack.length > 0) {
        const member = stack.pop()!;
        onStack.delete(member);
        component.push(member);
        if (member === node) break;
      }
      if (component.length > 1) cycles.push(component.sort());
    }
  };

  for (const node of [...graph.keys()].sort()) {
    if (!index.has(node)) strongConnect(node);
  }
  return cycles;
}

describe("前端分层依赖门禁", () => {
  const { graph, unresolved } = buildGraph();

  it("所有相对导入都能解析到源码或明确的静态资源", () => {
    expect(unresolved).toEqual([]);
  });

  it("依赖方向只允许外层指向内层", () => {
    const violations: string[] = [];
    for (const [source, targets] of graph) {
      const fromLayer = layerOf(source);
      for (const target of targets) {
        const toLayer = layerOf(target);
        if (!ALLOWED_LAYER_DEPS[fromLayer]?.has(toLayer)) {
          violations.push(`${source} (${fromLayer}) -> ${target} (${toLayer})`);
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("仅组合根 shell/AppShell.tsx 装配 routes 页面", () => {
    const violations: string[] = [];
    for (const [source, targets] of graph) {
      if (layerOf(source) !== "shell") continue;
      for (const target of targets) {
        if (layerOf(target) === "routes" && source !== "shell/AppShell.tsx") {
          violations.push(`${source} -> ${target}`);
        }
      }
    }
    expect(violations).toEqual([]);
  });

  it("非测试源码之间没有文件级循环依赖", () => {
    expect(findCycles(graph)).toEqual([]);
  });
});

describe("workspace 包依赖边界", () => {
  function workspaceDeps(relPath: string): string[] {
    const pkg = JSON.parse(readFileSync(resolve(REPO_ROOT, relPath), "utf8")) as {
      dependencies?: Record<string, string>;
      devDependencies?: Record<string, string>;
    };
    return Object.entries({ ...pkg.dependencies, ...pkg.devDependencies })
      .filter(([name]) => name.startsWith("@investment-steward/"))
      .map(([name]) => name.slice("@investment-steward/".length))
      .sort();
  }

  it("共享包不依赖应用且保持单向依赖", () => {
    expect(workspaceDeps("packages/domain-contracts/package.json")).toEqual([]);
    expect(workspaceDeps("packages/host-bridge/package.json")).toEqual([]);
    expect(workspaceDeps("packages/ui-card-schemas/package.json")).toEqual(["domain-contracts"]);
    expect(workspaceDeps("apps/desktop-host/package.json")).toEqual(["host-bridge"]);
    expect(workspaceDeps("apps/web-shell/package.json")).toEqual([
      "domain-contracts",
      "host-bridge",
      "ui-card-schemas",
    ]);
  });

  it("web-shell 源码不导入未声明的 workspace 包", () => {
    const declared = new Set(workspaceDeps("apps/web-shell/package.json"));
    const used = new Set<string>();
    for (const file of listSourceFiles(SRC_DIR)) {
      for (const spec of extractSpecifiers(readFileSync(file, "utf8"))) {
        if (!spec.startsWith("@investment-steward/")) continue;
        used.add(spec.slice("@investment-steward/".length).split("/")[0]!);
      }
    }
    const undeclared = [...used].filter((name) => !declared.has(name)).sort();
    expect(undeclared).toEqual([]);
  });
});
