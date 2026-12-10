// 服务地址：家里和公司两台电脑上的 IronM。打包时用 EXPO_PUBLIC_API_BASE 带上候选地址（逗号分隔），
// 启动时先试上次能用的，不行再逐台探测，通的那台就用；「我 → 服务地址」和登录页底部可以手动指定。
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

const KEY = "iron.apiBase"; // 手动指定的地址
const LAST = "iron.apiBase.last"; // 上次探测/使用成功的地址

// 家里 192.168.1.8（路由器里把 IP 固定给了这台电脑），公司 192.168.21.73。
const LIST: string[] = ((process.env.EXPO_PUBLIC_API_BASE as string | undefined) ?? "http://192.168.1.8:18090,http://192.168.21.73:18090")
  .split(",")
  .map((x: string) => x.trim().replace(/\/+$/, ""))
  .filter(Boolean);

let current = LIST[0] ?? "http://127.0.0.1:18090";
let manual = "";

/** 这次请求用的地址。 */
export function apiBase(): string {
  return current;
}

/** 打包时带进来的候选地址。 */
export function candidates(): readonly string[] {
  return LIST;
}

/** 手动指定过的地址；空串表示自动。 */
export function manualBase(): string {
  return manual;
}

/** 用户输入整理成标准写法：补 http://、去掉末尾斜杠。 */
export function normalizeBase(raw: string): string {
  const t = raw.trim().replace(/\/+$/, "");
  if (!t) return "";
  return /^https?:\/\//i.test(t) ? t : `http://${t}`;
}

const kv = {
  async get(k: string): Promise<string> {
    if (Platform.OS === "web") {
      try {
        return globalThis.localStorage?.getItem(k) ?? "";
      } catch {
        return "";
      }
    }
    try {
      return (await SecureStore.getItemAsync(k)) ?? "";
    } catch {
      return "";
    }
  },
  async set(k: string, v: string): Promise<void> {
    if (Platform.OS === "web") {
      try {
        if (v) globalThis.localStorage?.setItem(k, v);
        else globalThis.localStorage?.removeItem(k);
      } catch {
        // 隐私模式：这次会话里记着就行
      }
      return;
    }
    try {
      if (v) await SecureStore.setItemAsync(k, v);
      else await SecureStore.deleteItemAsync(k);
    } catch {
      // 存不进去不影响这次会话
    }
  },
};

/** 这台电脑的服务在不在。只要回了 HTTP（哪怕是 401/404）就说明网络通。 */
async function alive(base: string, ms: number): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    const res = await fetch(`${base}/iron/`, { signal: ctrl.signal });
    return res.status < 500;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/** 按候选顺序探测，用第一台通的。并发探测，总耗时不超过一次超时。 */
async function probeAll(): Promise<string> {
  const results = await Promise.all(LIST.map(async (b) => ({ base: b, ok: await alive(b, 1500) })));
  lastReport = results;
  const hit = results.find((r) => r.ok)?.base ?? "";
  if (hit) {
    current = hit;
    void kv.set(LAST, hit);
  }
  return current;
}

export type ProbeResult = { base: string; ok: boolean };
let lastReport: ProbeResult[] = [];

/** 最近一次探测的结果（服务地址设置页用来显示哪台通）。 */
export function lastProbe(): ProbeResult[] {
  return lastReport;
}

let probing: Promise<string> | null = null;

/** 探测所有候选地址并切换（同时多次调用只探一轮）。 */
export function resolveApiBase(): Promise<string> {
  if (!probing) probing = probeAll().finally(() => (probing = null));
  return probing;
}

/** App 启动时调用：手动指定过就照旧，否则先试上次能用的，再全量探测。 */
export async function loadApiBase(): Promise<string> {
  manual = await kv.get(KEY);
  if (manual) {
    current = manual;
    return current;
  }
  const last = await kv.get(LAST);
  if (last && (await alive(last, 900))) {
    current = last;
    return current;
  }
  return resolveApiBase();
}

/** 某台连不上时调用：换一台能通的回来。手动指定过就只重试它本身。 */
export async function recheckAfterFailure(failed: string): Promise<boolean> {
  const list = manual ? [manual] : LIST.filter((b) => b !== failed);
  if (!list.length) return false;
  const hits = await Promise.all(list.map(async (b) => ((await alive(b, 1500)) ? b : "")));
  const hit = hits.find(Boolean) ?? "";
  if (!hit) return false;
  current = hit;
  if (!manual) void kv.set(LAST, hit);
  return true;
}

/** 手动固定用某个地址；先确认它真的能通，免得存了个错地址。 */
export async function setManualBase(raw: string): Promise<string> {
  const base = normalizeBase(raw);
  if (!base) throw new Error("地址不能为空");
  if (!(await alive(base, 2000))) throw new Error(`这个地址连不上：${base}\n确认电脑上的 IronM 开着，手机和电脑在同一个 Wi-Fi。`);
  manual = base;
  current = base;
  await kv.set(KEY, base);
  await kv.set(LAST, base);
  return base;
}

/** 改回自动：清掉手动地址，重新探测。 */
export async function clearManualBase(): Promise<string> {
  manual = "";
  await kv.set(KEY, "");
  return resolveApiBase();
}
