import { toast } from "sonner";

const operations = {
  "/api/gateway/models": "拉取网关模型", "/api/gateway/connect": "测试并启用自定义网关",
  "/api/codex-models": "读取本机模型目录", "/api/analysis-model": "保存模型选择",
  "/api/state": "读取工作台状态", "/api/connect": "连接 Codex", "/api/disconnect": "暂停后台分析",
  "/api/activate": "切换项目", "/api/folder-picker": "选择归档目录", "/api/open-folder": "打开项目目录",
  "/api/hotkey-keys": "读取可用快捷键", "/api/quit": "退出工作台",
  "/api/project": "保存项目", "/api/import": "导入截图", "/api/edit": "保存标注", "/api/delete": "删除截图",
  "/api/retry": "提交重新分析", "/api/related-entries": "读取相关条目", "/api/editor/open": "打开截图",
  "/api/stop-analysis": "停止截图分析",
  "/api/capture-settings": "保存截屏设置", "/api/reasoning-effort": "保存推理强度", "/api/resolve": "更新问题状态",
};

let healthCheck;
function workbenchResponds() {
  if (!healthCheck) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1500);
    healthCheck = fetch("/health", { cache: "no-store", signal: controller.signal })
      .then(async response => response.ok && (await response.json())?.app === "lqa-helper")
      .catch(() => false)
      .finally(() => { clearTimeout(timer); healthCheck = null; });
  }
  return healthCheck;
}

export async function api(path, body, { keepalive = false, signal } = {}) {
  const upload = body instanceof FormData;
  const options = body === undefined ? {} : {
    method: "POST",
    headers: upload ? { "X-LQA-UI": "1" } : { "Content-Type": "application/json", "X-LQA-UI": "1" },
    body: upload ? body : JSON.stringify(body),
    keepalive,
  };
  const route = path.split("?")[0];
  const operation = upload ? "导入项目参考文件" : operations[route] || (body === undefined ? "读取工作台数据" : "提交操作");
  let response, data;
  try {
    response = await fetch(path, { ...options, signal });
    data = await response.json();
  } catch (cause) {
    if (signal?.aborted || route.startsWith("/api/preview/")) throw cause;
    if (response && (!response.ok || cause instanceof SyntaxError)) {
      throw Object.assign(new Error(`「${operation}」收到了 HTTP ${response.status}，浏览器无法读取返回的工作台数据。请检查启动窗口后重试。`, { cause }), { status: response.status });
    }
    const reachable = await workbenchResponds();
    if (signal?.aborted) throw signal.reason;
    const recovery = body === undefined ? "请稍后重试。" : "请先核对操作是否已生效，再重试。";
    const message = reachable
      ? `本机工作台可以访问，但浏览器未收到「${operation}」的完整响应。${recovery}`
      : `浏览器无法联系本机工作台（${location.host}），未收到「${operation}」的响应。如果启动窗口已关闭，请双击 Start.cmd。若窗口仍在运行，请核对其中显示的地址。服务恢复后，本页会自动重连。${body === undefined ? "" : "请先核对操作是否已生效，再重试。"}`;
    throw new Error(message, { cause });
  }
  if (!response.ok) {
    const detail = data?.error;
    const message = /^(?:TypeError:\s*)?(?:failed to fetc(?:h)?|fetch failed)\.?$/i.test(detail?.trim?.())
      ? `工作台在执行「${operation}」时获取数据失败（HTTP ${response.status}）。请检查启动窗口中的错误信息后重试。`
      : detail || `「${operation}」失败（HTTP ${response.status}）。`;
    throw Object.assign(new Error(message), { status: response.status });
  }
  return data;
}

export function reportError(error) {
  toast.error(error.message || String(error), { duration: 6500 });
}

export function displayTime(shot) {
  return new Date(shot.created * 1000).toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
}

export function openShot(id) {
  location.hash = "shot=" + id;
}

export function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("无法读取所选文件。"));
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.readAsDataURL(file);
  });
}
