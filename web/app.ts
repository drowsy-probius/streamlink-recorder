interface Provider {
  id: number;
  name: string;
  language: string;
  script: string;
  env_file: string;
}
interface Status {
  state: string;
  title?: string;
  file?: string;
  message?: string;
  seconds?: number;
  video?: string;
  quality?: string;
  bitrate?: number;
  samples?: number[];
  started?: number;
  size?: number;
  parts?: number;
}
interface Job {
  domain: string;
  icon_revision: number;
  id: number;
  name: string;
  url: string;
  quality: string;
  proxy: string;
  provider_id: number | null;
  provider_name: string | null;
  enabled: number;
  encoder: string;
  options: string;
  device: string;
  keep_ts: number;
  status: Status;
}
interface Conversion {
  id: number;
  name: string;
  file: string;
  encoder: string;
  state: string;
  message: string;
  progress: number;
  source_size: number;
  output_size: number;
  keep_ts: number;
}
interface State {
  jobs: Job[];
  providers: Provider[];
  conversions: Conversion[];
  recordings: (Status & {name: string; started: number})[];
  encoders: Record<string, string>;
  streamlink: string;
  disk?: { path: string; total: number; used: number; free: number } | null;
  worker_online: boolean;
}
const labels: Record<string, string> = {
  recording: "녹화 중",
  checking: "확인 중",
  waiting: "방송 대기",
  paused: "일시 정지",
  error: "오류",
  queued: "대기",
  converting: "변환 중",
  done: "완료",
  off: "아무것도 안 함 · TS 그대로 유지",
  copy: "리먹스 · 재인코딩 없음",
  libx264: "H.264 · CPU",
  libx265: "H.265 · CPU",
  h264_vaapi: "H.264 · VA-API",
  hevc_vaapi: "H.265 · VA-API (Arc A380 우선)",
  h264_qsv: "H.264 · Intel QSV",
  hevc_qsv: "H.265 · Intel QSV",
  h264_nvenc: "H.264 · NVIDIA",
  hevc_nvenc: "H.265 · NVIDIA",
};
const el = <T extends HTMLElement = HTMLElement>(id: string): T =>
  document.getElementById(id) as T;
const jobForm = el<HTMLFormElement>("job-form"),
  providerForm = el<HTMLFormElement>("provider-form");
const encoder = el<HTMLSelectElement>("encoder"),
  options = el<HTMLInputElement>("options");
const language = el<HTMLSelectElement>("language"),
  script = el<HTMLTextAreaElement>("script"),
  envFile = el<HTMLInputElement>("env-file"),
  provider = el<HTMLSelectElement>("provider-select"),
  device = el<HTMLInputElement>("device");
const keep = jobForm.elements.namedItem("keep_ts") as HTMLInputElement;
let state: State,
  editing: number | undefined,
  editingProvider: number | undefined;
let timer = 0;
function toast(message: string): void {
  const text = el("toast");
  text.textContent = message;
  text.hidden = false;
  clearTimeout(timer);
  timer = window.setTimeout((): void => {
    text.hidden = true;
  }, 3800);
}
function fail(error: unknown): void {
  toast(error instanceof Error ? error.message : "연결에 실패했습니다.");
}
async function api<T>(
  path: string,
  method: string = "GET",
  data?: object,
): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok)
    throw new Error(result.error || "요청을 처리하지 못했습니다.");
  return result as T;
}
async function change(
  path: string,
  method: string,
  data?: object,
): Promise<void> {
  await api(path, method, data);
  document.querySelector<HTMLDialogElement>("dialog[open]")?.close();
  await refresh();
}
function node(
  tag: string,
  content: string = "",
  type: string = "",
): HTMLElement {
  const e = document.createElement(tag);
  e.className = type;
  e.textContent = content;
  return e;
}
function button(
  text: string,
  action: () => unknown,
  type: string = "",
): HTMLElement {
  const b = node("button", text, type);
  b.onclick = (): void => {
    Promise.resolve(action()).catch(fail);
  };
  return b;
}
function size(bytes: number): string {
  return bytes < 1048576
    ? (bytes / 1024).toFixed(0) + " KB"
    : bytes < 1073741824
      ? (bytes / 1048576).toFixed(1) + " MB"
      : (bytes / 1073741824).toFixed(2) + " GB";
}
function showStorage(data: State): void {
  const disk = data.disk;
  const bar = el<HTMLProgressElement>("disk-bar");
  const details = el("disk-details");
  el("disk-path").textContent = "녹화 저장소" + (disk ? " · " + disk.path : "");
  bar.hidden = !disk || !disk.total;
  if (!disk || !disk.total) {
    details.textContent = data.worker_online ? "용량 조회 불가" : "워커 오프라인";
    return;
  }
  function capacity(bytes: number): string {
    const unit = bytes >= 2 ** 40 ? 4 : bytes >= 2 ** 30 ? 3 : 2;
    return (bytes / 1024 ** unit).toFixed(2) + " " + ["", "", "MiB", "GiB", "TiB"][unit];
  }
  bar.value = (disk.used / disk.total) * 100;
  bar.classList.toggle("high", disk.free / disk.total < 0.1);
  details.textContent = `전체 ${capacity(disk.total)} · 사용 ${capacity(disk.used)} (${bar.value.toFixed(1)}%) · 남음 ${capacity(disk.free)}`;
}
function duration(s: number): string {
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60]
    .map((v: number): string => String(v).padStart(2, "0"))
    .join(":");
}
function row(
  title: string,
  status: string,
  detail: string,
  sub: string,
  actions: HTMLElement[],
  metric?: HTMLElement,
): HTMLElement {
  const outer = node("div", "", "row"),
    info = node("div", "", "info"),
    name = node("div", title, "name");
  if (status)
    name.prepend(node("span", labels[status] || status, "badge " + status));
  info.append(name, node("p", detail));
  if (sub) info.append(node("p", sub));
  outer.append(info);
  if (metric) outer.append(metric);
  if (actions.length) {
    const bar = node("div", "", "actions");
    bar.append(...actions);
    outer.append(bar);
  }
  return outer;
}
function empty(
  title: string,
  detail: string,
  action?: HTMLElement,
): HTMLElement {
  const box = node("div", "", "empty");
  box.append(node("strong", title), node("p", detail));
  if (action) box.append(action);
  return box;
}
function recordingMetric(s: Status): HTMLElement {
  const metric = node("div", duration(s.seconds || 0), "metrics");
  metric.append(node("small", size(s.size || 0) + " · " + (s.parts || 0) + "개 파일"));
  const samples = s.samples || [];
  if (samples.length > 1) {
    const graph = document.createElement("canvas");
    graph.width = 300;
    graph.height = 54;
    graph.className = "bitrate";
    graph.title = "최근 구간별 TS 비트레이트 (Mbps)\n" + samples.join(" → ");
    const ctx = graph.getContext("2d");
    if (ctx) {
      const peak = Math.max(...samples, 0.001);
      ctx.strokeStyle = "#2853ce";
      ctx.lineWidth = 3;
      samples.forEach((v: number,i: number): void => ctx.lineTo(2+296*i/(samples.length-1), 51-48*v/peak));
      ctx.stroke();
      metric.append(graph);
    }
  }
  return metric;
}
function recordingInfo(s: Status): string {
  return [s.video || s.quality, s.bitrate ? "TS 평균 " + s.bitrate.toFixed(2) + " Mbps" : ""].filter(Boolean).join(" · ");
}
function historyRow(s: Status & {name: string; started: number}): HTMLElement {
  return row(s.name + " · " + new Date(s.started*1000).toLocaleString("ko-KR"),
    s.state === "paused" ? "중지" : s.state, recordingInfo(s), s.file || s.title || "", [], recordingMetric(s));
}

function jobRow(j: Job): HTMLElement {
  const s = j.status,
    active = s.state === "recording";
  const metric = active ? recordingMetric(s) : undefined;
  const item = row(
    j.name,
    s.state,
    [active ? recordingInfo(s) || j.quality : j.quality, labels[j.encoder], j.provider_name || "인증 없음"].join(
      "  ·  ",
    ),
    s.message || s.title || j.url.split("?")[0],
    [
      button(j.enabled ? "정지" : "시작", (): Promise<void> =>
        change("jobs/" + j.id + "/enabled", "POST", { enabled: !j.enabled }),
      ),
      ...(j.proxy
        ? [
            button("프록시 테스트", async (): Promise<void> =>
              toast(await testProxy(j.id)),
            ),
          ]
        : []),
      button("편집", (): void => editJob(j)),
      button(
        "삭제",
        (): unknown =>
          confirm("작업을 삭제할까요? 기존 녹화 파일은 유지합니다.") &&
          change("jobs/" + j.id, "DELETE"),
        "danger",
      ),
    ],
    metric,
  );
  if (j.domain) {
    const icon = new Image(20, 20);
    icon.className = "favicon";
    icon.alt = "";
    icon.title = j.domain;
    icon.src = "/api/favicon/" + encodeURIComponent(j.domain) + "?v=" + j.icon_revision;
    item.querySelector(".name")?.prepend(icon);
  }
  return item;
}
function conversionRow(c: Conversion): HTMLElement {
  const metric = node(
    "div",
    size(c.source_size) + (c.output_size ? " → " + size(c.output_size) : ""),
    "metrics",
  );
  if (c.state === "converting") {
    const progress = document.createElement("progress");
    progress.max = 100;
    progress.value = c.progress;
    metric.append(node("small", Math.floor(c.progress) + "%"), progress);
  }
  const title = c.state === "done" ? c.file.replace(/\.ts$/i, ".mp4") : c.file;
  return row(
    c.name,
    c.state,
    title,
    labels[c.encoder] +
      " · " +
      (c.message || (c.keep_ts ? "원본 보존" : "완료 후 TS 삭제")),
    c.state === "error"
      ? [
          button("재시도", (): Promise<void> =>
            change("conversions/" + c.id + "/retry", "POST", {}),
          ),
        ]
      : [],
    metric,
  );
}
async function testScript(
  scriptSource: string,
  scriptLanguage: string,
  envFilePath: string,
): Promise<string> {
  const result = await api<{
    headers: string[];
    variables: string[];
    streamlink_arguments: string[];
  }>("test", "POST", {
    script: scriptSource,
    language: scriptLanguage,
    env_file: envFilePath,
  });
  const variables = result.variables.length
    ? "env: " + result.variables.join(", ")
    : "env 없음";
  return (
    "독립 실행 성공 · " +
    variables +
    " · " +
    result.streamlink_arguments.join(" ")
  );
}
async function testProxy(id: number): Promise<string> {
  const result = await api<{ ip: string; country?: string; city?: string }>(
    "jobs/" + id + "/proxy-test",
    "POST",
    {},
  );
  return ["프록시 연결 성공", result.ip, result.country, result.city]
    .filter(Boolean)
    .join(" · ");
}
function providerRow(p: Provider): HTMLElement {
  return row(
    p.name,
    "",
    p.language === "python" ? "Python" : "Bash",
    state.jobs.filter((j: Job): boolean => j.provider_id === p.id).length +
      "개 작업 연결",
    [
      button("테스트", (): void => {
        editProvider(p);
        el("test").click();
      }),
      button("편집", (): void => editProvider(p)),
      button(
        "삭제",
        (): unknown =>
          confirm("이 스크립트 등록을 해제할까요?") &&
          change("providers/" + p.id, "DELETE"),
        "danger",
      ),
    ],
  );
}
let serial = 0;
async function refresh(): Promise<void> {
  const id = ++serial;
  try {
    const data = await api<State>("state");
    if (id !== serial) return;
    state = data;
    showStorage(data);
    const { jobs, providers, conversions } = data;
    el("history-list").replaceChildren(...(data.recordings.length
      ? data.recordings.map(historyRow)
      : [empty("녹화 이력이 없습니다", "녹화가 끝나면 회차별 통계가 표시됩니다.")]));
    el("connection").textContent = data.worker_online ? "● 워커 연결됨" : "워커 오프라인";
    el("connection").className = data.worker_online ? "badge online" : "badge error";
    el("environment").textContent = data.worker_online ? "Streamlink " + data.streamlink : "대시보드 연결됨";
    el("total").textContent = String(jobs.length);
    el("active").textContent = String(
      jobs.filter((j: Job): boolean => j.status.state === "recording").length,
    );
    el("pending").textContent = String(
      conversions.filter((c: Conversion): boolean =>
        ["queued", "converting"].includes(c.state),
      ).length,
    );
    el("errors").textContent = String(
      jobs.filter((j: Job): boolean => j.status.state === "error").length +
        conversions.filter((c: Conversion): boolean => c.state === "error")
          .length,
    );
    el("job-list").replaceChildren(
      ...(jobs.length
        ? jobs.map(jobRow)
        : [
            empty(
              "등록된 녹화 작업이 없습니다",
              "방송 주소를 등록하면 라이브 시작을 자동으로 감지합니다.",
              button("첫 작업 등록", (): void => editJob(), "primary"),
            ),
          ]),
    );
    el("provider-list").replaceChildren(
      ...(providers.length
        ? providers.map(providerRow)
        : [
            empty(
              "등록된 스크립트가 없습니다",
              "필요한 헤더를 JSON으로 출력하는 스크립트를 등록하세요.",
            ),
          ]),
    );
    el("conversion-list").replaceChildren(
      ...(conversions.length
        ? conversions.map(conversionRow)
        : [
            empty(
              "변환 내역이 없습니다",
              "MP4 변환을 켠 작업의 녹화가 끝나면 여기에 표시됩니다.",
            ),
          ]),
    );
    el("last").textContent = new Date().toLocaleTimeString("ko-KR");
  } catch {
    el("connection").textContent = "연결 끊김";
    el("connection").className = "badge error";
  }
}
function policy(): void {
  const off = encoder.value === "off";
  el("opts-label").hidden = off || encoder.value === "copy";
  const nvenc = encoder.value.endsWith("_nvenc");
  device.disabled = !nvenc && !encoder.value.endsWith("_vaapi") && !encoder.value.endsWith("_qsv");
  el("device-label").hidden = device.disabled;
  el("device-caption").textContent = nvenc ? "NVIDIA GPU 번호 (선택)" : "하드웨어 장치 경로 (선택)";
  device.placeholder = nvenc ? "자동 선택 · 직접 지정 시 0부터 시작" : "비워 두면 호환 GPU 자동 선택";
  el("keep-label").hidden = off;
  el("policy").textContent = off
    ? "녹화 파일을 TS로 저장합니다."
    : keep.checked
      ? "MP4와 원본 TS를 모두 보관합니다."
      : "MP4 검증이 끝나면 원본 TS를 삭제합니다. 실패 시 원본을 유지합니다.";
}
function editJob(j?: Job): void {
  if (!state) return;
  jobForm.reset();
  editing = j?.id;
  el("job-title").textContent = j ? "녹화 작업 편집" : "녹화 작업 추가";
  provider.replaceChildren(
    new Option("사용 안 함", ""),
    ...state.providers.map(
      (p: Provider): HTMLOptionElement => new Option(p.name, String(p.id)),
    ),
  );
  encoder.replaceChildren(
    ...Object.keys(state.encoders).map(
      (v: string): HTMLOptionElement => new Option(labels[v], v),
    ),
  );
  encoder.value = j?.encoder || "libx264";
  options.value = j?.options ?? state.encoders[encoder.value];
  keep.checked = !!j?.keep_ts;
  device.value = j?.device || "";
  device.dataset.nvenc = String(encoder.value.endsWith("_nvenc"));
  if (j) {
    for (const k of ["name", "url", "quality", "proxy"] as const)
      (jobForm.elements.namedItem(k) as HTMLInputElement).value = j[k];
    provider.value = j.provider_id ? String(j.provider_id) : "";
  }
  el("edit-note").hidden = j?.status.state !== "recording";
  policy();
  el<HTMLDialogElement>("job-dialog").showModal();
}
interface ScriptEditor {
  setValue(source: string): void;
  setOption(key: string, value: string): void;
  clearHistory(): void;
  save(): void;
  refresh(): void;
}
declare const CodeMirror: {
  fromTextArea(input: HTMLTextAreaElement, options: object): ScriptEditor;
};
let editor: ScriptEditor | undefined;
let testSequence = 0;
const resultPanel = el("test-result");
const runButton = el<HTMLButtonElement>("test");
const mode = (): string => language.value === "bash" ? "shell" : "python";
language.onchange = (): void => editor?.setOption("mode", mode());

function editProvider(p?: Provider): void {
  if (!state) return;
  providerForm.reset();
  editingProvider = p?.id;
  el("provider-title").textContent = p
    ? "인증 스크립트 편집"
    : "인증 스크립트 등록";
  ++testSequence;
  runButton.disabled = false;
  resultPanel.hidden = true;
  resultPanel.textContent = "";
  if (p) {
    language.value = p.language;
    script.value = p.script;
    envFile.value = p.env_file;
    (providerForm.elements.namedItem("name") as HTMLInputElement).value =
      p.name;
  }
  el<HTMLDialogElement>("provider-dialog").showModal();
  if (!editor && typeof CodeMirror !== "undefined") {
    editor = CodeMirror.fromTextArea(script, {
      lineNumbers: true, indentUnit: 4, tabSize: 4, lineWrapping: false,
      mode: mode(), extraKeys: {Tab: "insertSoftTab"},
    });
  }
  editor?.setOption("mode", mode());
  editor?.setValue(script.value);
  editor?.clearHistory();
  editor?.refresh();
}
document
  .querySelectorAll<HTMLButtonElement>("[data-tab]")
  .forEach((b: HTMLButtonElement): void => {
    b.onclick = (): void => {
      for (const tab of document.querySelectorAll("[data-tab]"))
        tab.classList.toggle("selected", tab === b);
      for (const panel of document.querySelectorAll<HTMLElement>("section"))
        panel.hidden = panel.id !== b.dataset.tab;
    };
  });
for (const b of document.querySelectorAll<HTMLButtonElement>("[data-close]"))
  b.onclick = (): void => b.closest("dialog")?.close();
el("new-job").onclick = (): void => editJob();
el("new-provider").onclick = (): void => editProvider();
encoder.onchange = (): void => {
  if (device.dataset.nvenc !== String(encoder.value.endsWith("_nvenc"))) device.value = "";
  device.dataset.nvenc = String(encoder.value.endsWith("_nvenc"));
  options.value = state.encoders[encoder.value];
  policy();
};
keep.onchange = policy;
runButton.onclick = async (): Promise<void> => {
  const id = ++testSequence;
  editor?.save();
  runButton.disabled = true;
  resultPanel.hidden = false;
  resultPanel.className = "";
  resultPanel.textContent = "실행 중…";
  try {
    const message = await testScript(script.value, language.value, envFile.value);
    if (id === testSequence) resultPanel.textContent = message;
  } catch (error) {
    if (id !== testSequence) return;
    resultPanel.className = "failed";
    resultPanel.textContent = error instanceof Error ? error.message : "테스트 실패";
  } finally {
    if (id === testSequence) {
      runButton.disabled = false;
      resultPanel.scrollTop = 0;
      resultPanel.scrollIntoView({block: "nearest"});
      editor?.refresh();
    }
  }
};
function save(form: HTMLFormElement, path: string, id?: number): void {
  const data: Record<string, unknown> = Object.fromEntries(new FormData(form));
  if (form === jobForm) data.keep_ts = keep.checked;
  change(path + (id ? "/" + id : ""), id ? "PUT" : "POST", data).catch((e: Error): void => {
    window.alert(e.message);
  });
}
jobForm.onsubmit = (e: SubmitEvent): void => {
  e.preventDefault();
  save(jobForm, "jobs", editing);
};
providerForm.onsubmit = (e: SubmitEvent): void => {
  e.preventDefault();
  editor?.save();
  save(providerForm, "providers", editingProvider);
};
void refresh();
window.setInterval(refresh, 3000);
