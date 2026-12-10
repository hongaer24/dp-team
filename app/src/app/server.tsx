// 服务地址：家里和公司各一台电脑上的 IronM。平时自动探测，哪台通就用哪台；
// 连不上时进这里能看到每台通不通，也可以手动固定一个地址（比如在别处用）。
import { useCallback, useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { apiBase, candidates, clearManualBase, lastProbe, manualBase, type ProbeResult, setManualBase } from "@/config";
import { BackLink } from "@/features/record/kit";
import { Button, Field, LinkButton, Note, PageTitle, Panel, Screen, T } from "@/ui/pixel";
import { color, space } from "@/ui/theme";

type Msg = { tone: "error" | "muted" | "ok"; text: string };

const host = (base: string) => base.replace(/^https?:\/\//, "");

export default function Server() {
  const [current, setCurrent] = useState(apiBase());
  const [manual, setManual] = useState(manualBase());
  const [probe, setProbe] = useState<ProbeResult[]>(lastProbe());
  const [input, setInput] = useState("");
  const [msg, setMsg] = useState<Msg>({ tone: "muted", text: "" });
  const [busy, setBusy] = useState(false);

  const auto = useCallback(async () => {
    setBusy(true);
    setMsg({ tone: "muted", text: "正在探测两台电脑…" });
    try {
      const base = await clearManualBase();
      const report = lastProbe();
      setCurrent(base);
      setManual("");
      setProbe(report);
      setMsg(
        report.some((x) => x.ok)
          ? { tone: "ok", text: `正在用 ${host(base)}` }
          : { tone: "error", text: "两台都连不上：确认电脑上的 IronM 开着，手机和电脑在同一个 Wi-Fi。" },
      );
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }, []);

  // 进来先探一次；手动指定过就尊重它，只显示当前地址
  useEffect(() => {
    if (manualBase()) return;
    void auto();
  }, [auto]);

  const save = async () => {
    if (!input.trim()) return;
    setBusy(true);
    setMsg({ tone: "muted", text: "正在确认这个地址…" });
    try {
      const base = await setManualBase(input);
      setCurrent(base);
      setManual(base);
      setProbe([]);
      setInput("");
      setMsg({ tone: "ok", text: `以后固定用 ${host(base)}` });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen>
      <BackLink label="返回" fallback="/me" />
      <PageTitle>服务地址</PageTitle>
      <Panel style={s.card}>
        <View style={s.line}>
          <T muted>正在用</T>
          <Text style={s.base}>{host(current)}</Text>
        </View>
        <View style={s.line}>
          <T muted>方式</T>
          <T>{manual ? "手动固定" : "自动探测"}</T>
        </View>
      </Panel>

      <T muted>打包时带了这几台电脑：</T>
      <Panel style={s.card}>
        {candidates().map((b) => {
          const r = probe.find((x) => x.base === b);
          return (
            <View key={b} style={s.line}>
              <Text style={s.base}>{host(b)}</Text>
              <T muted>{b === current ? "正在用" : r ? (r.ok ? "连得上" : "连不上") : ""}</T>
            </View>
          );
        })}
      </Panel>
      <Button kind="ghost" title={busy ? "正在探测…" : "自动探测并切换"} onPress={() => void auto()} disabled={busy} />

      <T muted>手动指定（比如在别处用，或者 IP 变了）：</T>
      <Field
        value={input}
        onChangeText={setInput}
        placeholder="比如 192.168.1.8:18090"
        accessibilityLabel="服务地址"
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType="url"
        returnKeyType="done"
        onSubmitEditing={() => void save()}
      />
      <Button title="确认这个地址" onPress={() => void save()} disabled={busy || !input.trim()} />
      {manual ? <LinkButton title="改回自动探测" onPress={() => void auto()} /> : null}
      <Note tone={msg.tone}>{msg.text}</Note>
      <Note>
        {`自动探测约一两秒，只认这个 App 打包时带的地址；地址变了要重打一个包。电脑上要用「启动IronM手机版」启动（不是 start-windows 那个），手机和电脑连同一个 Wi-Fi。`}
      </Note>
    </Screen>
  );
}

const s = StyleSheet.create({
  card: { gap: space.s },
  line: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space.m },
  base: { color: color.ink, fontSize: 16, fontWeight: "600" },
});
