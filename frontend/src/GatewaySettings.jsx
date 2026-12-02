import { useState } from "react";
import { LoaderCircle, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { api } from "./api";

export const MANAGED_PROVIDER = "lqa-custom-gateway";

export function GatewaySettings({ state, disabled, setBusy, refresh, pause }) {
  const saved = state.customGateway;
  const [baseUrl, setBaseUrl] = useState(saved.baseUrl), [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(saved.model), [effort, setEffort] = useState(saved.effort);
  const [models, setModels] = useState(null), [pending, setPending] = useState(""), [error, setError] = useState("");
  const sameAddress = baseUrl.trim().replace(/\/+$/, "") === saved.baseUrl;
  const hasKey = sameAddress && saved.hasKey;
  const canLoad = !disabled && baseUrl.trim() && (apiKey.trim() || hasKey);
  const selected = models?.find(item => item.id === model);
  const labels = { none: "None", minimal: "Minimal", ...state.reasoningEfforts };
  const efforts = (selected?.levels ?? Object.keys(labels)).filter(level => Object.hasOwn(labels, level));
  const level = efforts.includes(effort) ? effort : "";
  const choices = models ?? (model ? [{ id: model }] : []);
  const active = state.modelProvider === MANAGED_PROVIDER && state.connected;

  function changeConnection(update, value) {
    update(value);
    setModels(null);
    setModel("");
    setEffort("");
    setError("");
  }
  async function run(operation, task) {
    setPending(operation);
    setBusy(true);
    setError("");
    try { await task(); }
    catch (err) { setError(err.message); }
    finally { setPending(""); setBusy(false); }
  }
  async function loadModels() {
    await run("models", async () => {
      const data = await api("/api/gateway/models", { baseUrl, apiKey });
      setModels(data.models);
      if (!data.models.some(item => item.id === model)) {
        setModel("");
        setEffort("");
      }
    });
  }
  async function enable(event) {
    event.preventDefault();
    if (!canLoad || !model) return;
    await run("test", async () => {
      await api("/api/gateway/connect", { baseUrl, apiKey, analysisModel: model, reasoningEffort: level });
      await refresh();
      setApiKey("");
      toast.success("合成截图测试通过，后台分析已启用");
    });
  }

  return <form className="form-stack" onSubmit={enable}>
    <div className="field"><Label htmlFor="gateway-base-url">Base URL</Label>
      <Input id="gateway-base-url" value={baseUrl} onChange={e => changeConnection(setBaseUrl, e.target.value)}
        placeholder="https://gateway.example.com/v1" autoComplete="off" spellCheck={false} disabled={disabled} />
      <p className="hint">使用支持流式 Responses API 和图片输入的网关。</p>
    </div>
    <div className="field"><Label htmlFor="gateway-key">API Key</Label>
      <div className="flex gap-2"><Input id="gateway-key" type="password" value={apiKey}
        placeholder={hasKey ? "留空使用已保存的 Key" : "输入公司网关的 Key"}
        onChange={e => changeConnection(setApiKey, e.target.value)} autoComplete="new-password" disabled={disabled} />
        <Button id="load-gateway-models" type="button" variant="outline" disabled={!canLoad} onClick={loadModels}>
          {pending === "models" && <LoaderCircle className="animate-spin" />}拉取模型
        </Button>
      </div>
    </div>
    <div className="field"><Label htmlFor="analysis-model">分析模型</Label>
      <NativeSelect id="analysis-model" value={model} disabled={disabled || !choices.length}
        onChange={e => { setModel(e.target.value); setEffort(""); setError(""); }}>
        <NativeSelectOption value="">{choices.length ? "选择模型" : "先拉取模型"}</NativeSelectOption>
        {choices.map(item => <NativeSelectOption key={item.id} value={item.id}>{item.id}</NativeSelectOption>)}
      </NativeSelect>
    </div>
    <div className="field"><Label htmlFor="reasoning-effort">推理强度</Label>
      <NativeSelect id="reasoning-effort" value={level} disabled={disabled || !model}
        onChange={e => { setEffort(e.target.value); setError(""); }}>
        <NativeSelectOption value="">跟随模型默认</NativeSelectOption>
        {efforts.map(id => <NativeSelectOption key={id} value={id}>{labels[id]}</NativeSelectOption>)}
      </NativeSelect>
      {selected && selected.levels === null && <p className="hint">网关未提供强度信息，所选强度以测试结果为准。</p>}
    </div>
    {error && <Alert variant="destructive" role="alert"><TriangleAlert /><AlertDescription>{error}</AlertDescription></Alert>}
    <p className="hint" role="status">
      {saved.runtimeSource === "local" && "将使用这台电脑已有的 Codex。 "}
      {!saved.runtimeReady && `首次测试会自动下载约 ${Math.round(saved.downloadBytes / 1048576)} MiB 的 Codex 运行时。\u0020`}
      测试使用合成截图。启用后，排队的截图和项目参考文本会交给这个网关分析。
    </p>
    <DialogFooter>
      {active && <Button id="disconnect" type="button" variant="outline" disabled={disabled} onClick={pause}>暂停后台分析</Button>}
      <Button id="test-gateway" type="submit" disabled={!canLoad || !model}>
        {pending === "test" ? <><LoaderCircle className="animate-spin" />{saved.runtimeReady ? "正在测试…" : "正在准备 Codex…"}</> : "测试并启用"}
      </Button>
    </DialogFooter>
  </form>;
}
