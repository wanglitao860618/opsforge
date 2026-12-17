/* opsforge Web 控制台 —— 原生 JS，无构建、无外部依赖
 * 分区：① 常量与 Mock  ② api() 封装  ③ 通用工具  ④ 导航
 *       ⑤ 五个 render 函数  ⑥ 确认弹窗 / toast  ⑦ 事件绑定与初始化
 */

// ─────────────────────────────────────────────────────────────
// ① 常量与 Mock（交付时保持 false；仅在无后端自测时临时改为 true）
// ─────────────────────────────────────────────────────────────
const USE_MOCK = false;

const MOCK = {
  version: '1.0.0-mock',
  config: {
    env_file: 'C:/Users/Administrator/.opsforge/.env',
    strict_host_key: false,
    host_count: 2,
    hosts: [
      { name: 'web01', host: '10.0.0.11', port: 22, user: 'root', auth: 'key' },
      { name: 'db01', host: '10.0.0.21', port: 22, user: 'ops', auth: 'password' }
    ]
  },
  rawText: [
    '# opsforge .env（示例文本，敏感值已脱敏）',
    'SSH_USER=root',
    'SSH_PASSWORD=***',
    'SSH_KEY_PASSPHRASE=***',
    'DB_PASSWORD=***',
    'JENKINS_TOKEN=***',
    'GITLAB_TOKEN=***',
    'SSH_STRICT_HOST_KEY=no'
  ].join('\n'),
  audit: {
    entries: [
      { ts: '2026-12-15T14:32:10', event: 'script_run', script: 'ops.py', command: 'ops.py inspect --json', ok: true, exit_code: 0, elapsed_ms: 1280, targets: ['web01', 'db01'] },
      { ts: '2026-12-15T14:28:04', event: 'script_run', script: 'ops.py', command: 'ops.py exec "df -h" --target web01', ok: true, exit_code: 0, elapsed_ms: 356, targets: ['web01'] },
      { ts: '2026-12-15T14:20:51', event: 'script_run', script: 'db_ops.py', command: 'db_ops.py health --db-type mysql', ok: false, exit_code: 1, elapsed_ms: 2041, targets: ['db01'] },
      { ts: '2026-12-15T14:05:22', event: 'script_run', script: 'ops.py', command: 'ops.py test', ok: true, exit_code: 0, elapsed_ms: 612, targets: ['web01', 'db01'] },
      { ts: '2026-12-15T13:58:17', event: 'script_run', script: 'devops_ops.py', command: 'devops_ops.py docker ps --name web-nginx', ok: true, exit_code: 0, elapsed_ms: 489, targets: ['web01'] }
    ]
  },
  // 与 docs/examples/inspect_report.example.json 的 health_report 字段一致（评分 45 / 异常）
  health: {
    score: 45,
    level: '异常',
    host_count: 2,
    finding_count: 6,
    generated_at: '2026-12-15T14:35:24',
    findings: [
      { severity: 'high', host: 'web01', metric: 'disk', value: '90%', message: '磁盘使用率 90% 过高', suggestion: '清理日志/临时文件，或扩容挂载点' },
      { severity: 'warn', host: 'web01', metric: 'memory', value: '75%', message: '内存使用率 75% 偏高', suggestion: '排查占用进程，考虑扩容内存' },
      { severity: 'warn', host: 'web01', metric: 'docker', value: 'Exited', message: '容器 web-nginx 处于 Exited 状态', suggestion: '查看容器日志并重启异常容器' },
      { severity: 'warn', host: 'db01', metric: 'disk', value: '72%', message: '磁盘使用率 72% 偏高', suggestion: '关注增长趋势，清理无用日志' },
      { severity: 'warn', host: 'db01', metric: 'memory', value: '75%', message: '内存使用率 75% 偏高', suggestion: '排查占用进程，考虑扩容内存' },
      { severity: 'warn', host: 'db01', metric: 'load', value: '2.10/2 cores', message: '系统负载 2.10 超过 CPU 核数 2', suggestion: '排查高 CPU 进程，必要时扩容' }
    ]
  }
};

// CLI 命令目录：argv 为子命令 token（含 cicd 的二级平台/动作），fields 为命令专属参数。
const SCRIPTS = {
  ops: { label: 'ops · 系统运维', hint: 'SSH 连通性、远程命令、巡检、日志、服务与批量操作。' },
  db_ops: { label: 'db_ops · 数据库', hint: 'MySQL / PostgreSQL / Redis 连通性、健康、慢查询与备份。' },
  devops_ops: { label: 'devops_ops · DevOps', hint: 'Docker / K8s / Nginx / cron / 发布 / 编排 / 报告。' },
  cicd_ops: { label: 'cicd_ops · CI/CD', hint: 'Jenkins / GitLab 的查询、构建与流水线操作。' }
};

const SCRIPT_EXTRA_FIELDS = {
  db_ops: [
    { key: 'db_type', label: '数据库类型', flag: '--db-type', type: 'select', options: ['', 'mysql', 'postgres', 'redis'], hint: '留空时使用 .env 中的 DB_TYPE' }
  ]
};

const COMMON_FIELDS = [
  { key: 'target', label: '目标主机', flag: '--target', placeholder: 'name 或 host；留空=全部主机' },
  { key: 'hosts_file', label: '主机清单文件', flag: '--hosts-file', placeholder: '可选；覆盖 .env 主机清单' },
  { key: 'connect_timeout', label: '连接超时（秒）', flag: '--connect-timeout', type: 'number', default: '10' },
  { key: 'timeout', label: '命令超时（秒）', flag: '--timeout', type: 'number', default: '30' },
  { key: 'parallel', label: '并发数', flag: '--parallel', type: 'number', default: '5' }
];

const CHOICES = {
  serviceAction: ['status', 'start', 'stop', 'restart', 'enable', 'disable', 'list'],
  processAction: ['list', 'kill'],
  dockerAction: ['ps', 'images', 'logs', 'inspect', 'restart', 'stop', 'prune', 'compose'],
  k8sAction: ['get', 'describe', 'logs', 'restart', 'scale', 'rollout', 'undo', 'apply', 'events'],
  nginxAction: ['test', 'reload', 'status', 'logs', 'cert', 'connections'],
  cronAction: ['list', 'add', 'remove'],
  jenkinsAction: ['jobs', 'status', 'console', 'build', 'queue', 'nodes'],
  gitlabAction: ['projects', 'pipelines', 'pipeline', 'jobs', 'trace', 'trigger', 'retry', 'cancel', 'runners']
};

const COMMANDS = {
  ops: [
    { id: 'test', cmd: 'ops.test', label: 'test · 连通性测试', hint: '对所有（或指定）主机执行 SSH 连通性测试。', argv: ['test'], fields: [] },
    { id: 'exec', cmd: 'ops.exec', label: 'exec · 远程命令', hint: '危险命令会被服务端拦截，需确认后执行。', argv: ['exec'], mutating: true, fields: [{ key: 'command', label: '远程命令', type: 'positional', required: true, placeholder: '例如：df -h' }] },
    { id: 'inspect', cmd: 'ops.inspect', label: 'inspect · 系统巡检', hint: '采集 CPU / 内存 / 磁盘 / 负载 / 网络。', argv: ['inspect'], fields: [] },
    { id: 'upload', cmd: 'ops.upload', label: 'upload · 上传文件', hint: '递归上传本地文件或目录到远端。', argv: ['upload'], mutating: true, fields: [{ key: 'local', label: '本地路径', type: 'positional', required: true }, { key: 'remote', label: '远端绝对路径', type: 'positional', required: true }] },
    { id: 'download', cmd: 'ops.download', label: 'download · 下载文件', hint: '从远端递归下载文件/目录到本地目录。', argv: ['download'], fields: [{ key: 'remote', label: '远端路径', type: 'positional', required: true }, { key: 'local', label: '本地保存目录', type: 'positional', required: true }] },
    { id: 'service', cmd: 'ops.service', label: 'service · 服务管理', hint: 'status/start/stop/restart/enable/disable/list。', argv: ['service'], fields: [{ key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.serviceAction }, { key: 'name', label: '服务名', placeholder: 'list 时可省略' }] },
    { id: 'process', cmd: 'ops.process', label: 'process · 进程管理', hint: '查看进程或按名称/PID 终止。', argv: ['process'], fields: [{ key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.processAction }, { key: 'pattern', label: '进程名 / PID / 过滤词' }] },
    { id: 'logs', cmd: 'ops.logs', label: 'logs · 远程日志', hint: 'tail 查看远程日志并可按关键词过滤。', argv: ['logs'], fields: [{ key: 'path', label: '日志文件路径', type: 'positional', required: true, placeholder: '/var/log/nginx/error.log' }, { key: 'lines', label: '显示行数', flag: '--lines', type: 'number', default: '100' }, { key: 'grep', label: '关键词过滤', flag: '--grep' }] },
    { id: 'batch', cmd: 'ops.batch', label: 'batch · 批量命令', hint: '在多台主机批量执行命令，建议先用 test 验证范围。', argv: ['batch'], mutating: true, fields: [{ key: 'command', label: '批量命令', type: 'positional', required: true }] },
    { id: 'config', cmd: 'ops.config', label: 'config · 脱敏配置', hint: '查看 CLI 侧识别到的脱敏配置。', argv: ['config'], fields: [] }
  ],
  db_ops: [
    { id: 'ping', cmd: 'db_ops.ping', label: 'ping · 连通性', hint: '测试目标数据库连通性。', argv: ['ping'], fields: [] },
    { id: 'health', cmd: 'db_ops.health', label: 'health · 健康检查', hint: '版本 / 连接数 / 复制状态。', argv: ['health'], fields: [] },
    { id: 'query', cmd: 'db_ops.query', label: 'query · 查询', hint: '默认仅放行只读 SQL；写操作需服务端确认。', argv: ['query'], mutating: true, fields: [{ key: 'sql', label: 'SQL / Redis 命令', type: 'positional', required: true, placeholder: 'SELECT 1' }] },
    { id: 'slowlog', cmd: 'db_ops.slowlog', label: 'slowlog · 慢查询', hint: '慢查询 / 长事务分析。', argv: ['slowlog'], fields: [{ key: 'limit', label: '返回条数', flag: '--limit', type: 'number', default: '20' }] },
    { id: 'size', cmd: 'db_ops.size', label: 'size · 容量统计', hint: '库表容量统计。', argv: ['size'], fields: [] },
    { id: 'backup', cmd: 'db_ops.backup', label: 'backup · 逻辑备份', hint: 'mysqldump / pg_dump / BGSAVE，会在远端写文件。', argv: ['backup'], mutating: true, fields: [{ key: 'backup_dir', label: '远端备份目录', flag: '--backup-dir', default: '/tmp' }] },
    { id: 'config', cmd: 'db_ops.config', label: 'config · 脱敏配置', hint: '查看数据库脱敏配置，凭据不回显。', argv: ['config'], fields: [] }
  ],
  devops_ops: [
    { id: 'docker', cmd: 'devops_ops.docker', label: 'docker · 容器管理', hint: 'ps/images/logs/inspect/restart/stop/prune/compose。', argv: ['docker'], fields: [
      { key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.dockerAction },
      { key: 'name', label: '容器名', flag: '--name' },
      { key: 'lines', label: '日志行数', flag: '--lines', type: 'number', default: '100' },
      { key: 'grep', label: '关键词过滤', flag: '--grep' },
      { key: 'volumes', label: '同时清理数据卷（prune）', flag: '--volumes', type: 'checkbox', danger: true },
      { key: 'file', label: 'compose 文件', flag: '--file', default: 'docker-compose.yml' },
      { key: 'compose_action', label: 'compose 动作', flag: '--compose-action', type: 'select', options: ['up', 'down', 'restart', 'pull'] }
    ] },
    { id: 'k8s', cmd: 'devops_ops.k8s', label: 'k8s · 集群运维', hint: 'get/describe/logs/restart/scale/rollout/undo/apply/events。', argv: ['k8s'], fields: [
      { key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.k8sAction },
      { key: 'resource', label: '资源类型', flag: '--resource', default: 'pods' },
      { key: 'name', label: '资源名称', flag: '--name' },
      { key: 'namespace', label: '命名空间', flag: '--namespace' },
      { key: 'container', label: '容器名', flag: '--container' },
      { key: 'lines', label: '日志行数', flag: '--lines', type: 'number', default: '100' },
      { key: 'grep', label: '关键词过滤', flag: '--grep' },
      { key: 'replicas', label: '副本数（scale）', flag: '--replicas', type: 'number', default: '2' },
      { key: 'file', label: 'YAML 路径（apply）', flag: '--file' }
    ] },
    { id: 'nginx', cmd: 'devops_ops.nginx', label: 'nginx · 配置与日志', hint: 'test/reload/status/logs/cert/connections。', argv: ['nginx'], fields: [
      { key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.nginxAction },
      { key: 'path', label: '日志路径', flag: '--path', default: '/var/log/nginx/access.log' },
      { key: 'lines', label: '日志行数', flag: '--lines', type: 'number', default: '100' },
      { key: 'grep', label: '关键词过滤', flag: '--grep' },
      { key: 'cert_path', label: '证书路径', flag: '--cert-path', default: '/etc/nginx/ssl/server.crt' }
    ] },
    { id: 'cron', cmd: 'devops_ops.cron', label: 'cron · 定时任务', hint: '查看、添加或删除 crontab 条目。', argv: ['cron'], fields: [
      { key: 'action', label: '动作', type: 'select', required: true, options: CHOICES.cronAction },
      { key: 'entry', label: '完整 crontab 行（add）', flag: '--entry' },
      { key: 'pattern', label: '匹配关键词（remove）', flag: '--pattern' }
    ] },
    { id: 'deploy', cmd: 'devops_ops.deploy', label: 'deploy · 发布与回滚', hint: '变更类操作，执行前会二次确认。', argv: ['deploy'], mutating: true, fields: [
      { key: 'kind', label: '发布方式', type: 'select', required: true, options: ['', 'k8s', 'docker'] },
      { key: 'name', label: 'deployment 名', flag: '--name' },
      { key: 'image', label: '新镜像地址', flag: '--image' },
      { key: 'container', label: '容器名', flag: '--container' },
      { key: 'namespace', label: '命名空间', flag: '--namespace' },
      { key: 'file', label: 'compose 文件路径', flag: '--file' },
      { key: 'rollout_timeout', label: 'rollout 超时（秒）', flag: '--rollout-timeout', type: 'number', default: '120' },
      { key: 'auto_rollback', label: '失败时自动回滚', flag: '--auto-rollback', type: 'checkbox' }
    ] },
    { id: 'playbook', cmd: 'devops_ops.playbook', label: 'playbook · JSON 编排', hint: '按顺序执行 JSON 编排任务，可能包含变更步骤。', argv: ['playbook'], mutating: true, fields: [{ key: 'file', label: '编排 JSON 路径', type: 'positional', required: true }] },
    { id: 'report', cmd: 'devops_ops.report', label: 'report · 巡检报告', hint: '生成系统 + 容器 + 集群巡检采集结果。', argv: ['report'], fields: [] }
  ],
  cicd_ops: [
    ...CHOICES.jenkinsAction.map(action => ({
      id: `jenkins.${action}`, cmd: `cicd_ops.jenkins.${action}`, label: `jenkins · ${action}`,
      hint: action === 'build' ? '触发构建属于变更操作，执行前会二次确认。' : '只读查询 Jenkins 状态。',
      argv: ['jenkins', action], mutating: action === 'build',
      fields: [
        { key: 'job', label: 'Job 名称', flag: '--job' },
        { key: 'build', label: '构建号', flag: '--build', type: 'number' },
        { key: 'params', label: '构建参数（A=1&B=2）', flag: '--params' }
      ]
    })),
    ...CHOICES.gitlabAction.map(action => ({
      id: `gitlab.${action}`, cmd: `cicd_ops.gitlab.${action}`, label: `gitlab · ${action}`,
      hint: /^(trigger|retry|cancel)$/.test(action) ? '该动作会改变流水线状态，执行前会二次确认。' : '只读查询 GitLab 状态。',
      argv: ['gitlab', action], mutating: /^(trigger|retry|cancel)$/.test(action),
      fields: [
        { key: 'project', label: '项目路径（group/repo）', flag: '--project' },
        { key: 'pipeline', label: '流水线 ID', flag: '--pipeline', type: 'number' },
        { key: 'job_id', label: '作业 ID', flag: '--job-id', type: 'number' },
        { key: 'ref', label: '分支（trigger）', flag: '--ref' }
      ]
    }))
  ]
};

// 危险值：用于表单选择项的动态风险判定（不会被自动注入 --force）
const MUTATING_VALUES = new Set([
  'start', 'stop', 'restart', 'enable', 'disable', 'kill', 'prune', 'compose', 'up', 'down', 'pull',
  'reload', 'add', 'remove', 'scale', 'undo', 'apply', 'trigger', 'retry', 'cancel', 'build'
]);
const DANGEROUS_RE = /(rm\s+-rf|mkfs|dd\s+if=|shutdown|reboot|halt|chmod\s+-R|iptables\s+-F|drop\s+table|delete\s+from|truncate\s+table|:\(\)\{|>\s*\/dev\/sd[a-z])/i;
const METRIC_LABELS = { disk: '磁盘', memory: '内存', load: '负载', connect: '连通性', docker: '容器', k8s: '集群' };

// ─────────────────────────────────────────────────────────────
// ② api() 封装：统一处理非 2xx（尤其 409）、网络错误与 JSON 解析
// ─────────────────────────────────────────────────────────────
class ApiError extends Error {
  constructor(message, { status = 0, payload = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

async function api(path, { method = 'GET', body = null } = {}) {
  if (USE_MOCK) return mockApi(path, method, body);

  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body === null ? {} : { 'Content-Type': 'application/json' },
      body: body === null ? undefined : JSON.stringify(body),
      cache: 'no-store'
    });
  } catch (err) {
    throw new ApiError('无法连接本地服务，请确认控制台已启动（仅监听 127.0.0.1）。');
  }

  let payload = null;
  const text = await res.text();
  if (text) {
    try { payload = JSON.parse(text); }
    catch { throw new ApiError('服务端返回了非 JSON 内容，请检查后端日志。', { status: res.status }); }
  }

  if (!res.ok) {
    const hint = payload && (payload.hint || (payload.error && payload.error.message) || payload.message);
    throw new ApiError(hint || `请求失败（HTTP ${res.status}）`, { status: res.status, payload });
  }
  return payload;
}

async function mockApi(path, method, body) {
  await new Promise(resolve => setTimeout(resolve, 90));
  const clone = value => JSON.parse(JSON.stringify(value));
  if (method === 'GET' && path === '/api/health') return { ok: true, version: MOCK.version };
  if (method === 'GET' && path === '/api/config') return clone(MOCK.config);
  if (method === 'GET' && path === '/api/config/raw') return { text: MOCK.rawText };
  if (method === 'GET' && path === '/api/audit') return clone(MOCK.audit);
  if (method === 'POST' && path === '/api/analyze') return clone(MOCK.health);
  if (method === 'POST' && path === '/api/run') {
    const args = (body && body.args) || [];
    const dangerous = args.some(a => DANGEROUS_RE.test(String(a)) || MUTATING_VALUES.has(String(a).toLowerCase()));
    if (dangerous && !(body && body.confirmed)) {
      throw new ApiError('该操作会修改目标系统状态，请确认后再执行。', {
        status: 409,
        payload: { needs_confirmation: true, hint: `检测到变更类命令：${args.join(' ')}。确认后将以 confirmed:true 重发。` }
      });
    }
    return {
      schema: 'opsforge/1', command: (body && body.command) || 'ops.test', ok: true, exit_code: 0,
      data: MOCK.config.hosts.map(h => ({
        host: h.name, target: h.host, ok: true, exit_code: 0, stdout: 'mock output: ok', stderr: '',
        error: null, elapsed_ms: 312, command: `${(body && body.command) || 'ops.test'}（脱敏展示）`
      })),
      error: null, meta: { generated_at: new Date().toISOString(), elapsed_ms: 624, host_count: MOCK.config.host_count }
    };
  }
  throw new ApiError(`Mock 模式未覆盖的接口：${method} ${path}`, { status: 404 });
}

// ─────────────────────────────────────────────────────────────
// ③ 通用工具
// ─────────────────────────────────────────────────────────────
const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));

function esc(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
}

function formatTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', { hour12: false, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function defensiveRedact(text) {
  return String(text || '').split('\n').map(line => line.replace(
    /^(\s*[A-Za-z0-9_]*(?:PASSWORD|PASSPHRASE|PASS|PWD|TOKEN|SECRET|KEY|CREDENTIAL|AUTH)[A-Za-z0-9_]*\s*=\s*)(.+)$/,
    (match, prefix, value) => (/^\s*['"]?\*{3,}['"]?\s*$/.test(value) ? match : prefix + '***')
  )).join('\n');
}

function currentDef() {
  const list = COMMANDS[state.script] || [];
  return list.find(item => item.id === state.command) || list[0] || null;
}

function collectValues() {
  const values = {};
  $$('#ops-fields [data-key], #ops-common-fields [data-key]').forEach(el => {
    values[el.dataset.key] = el.type === 'checkbox' ? el.checked : el.value.trim();
  });
  return values;
}

function buildArgs(def, values) {
  const tokens = [...(def ? def.argv : [])];
  const fields = [...(def ? def.fields : []), ...(SCRIPT_EXTRA_FIELDS[state.script] || []), ...COMMON_FIELDS];
  for (const field of fields) {
    const raw = values[field.key];
    if (field.type === 'checkbox') {
      if (raw) tokens.push(field.flag);
      continue;
    }
    if (raw === undefined || raw === null || raw === '') continue;
    if (field.type === 'positional') tokens.push(String(raw));
    else tokens.push(field.flag, String(raw));
  }
  return tokens;
}

function isMutating(def, values, args) {
  if (!def) return false;
  if (def.mutating) return true;
  if (def.fields.some(f => f.type === 'checkbox' && f.danger && values[f.key])) return true;
  if (Object.values(values).some(v => typeof v === 'string' && MUTATING_VALUES.has(v.toLowerCase()))) return true;
  return args.some(arg => DANGEROUS_RE.test(String(arg)));
}

function setServiceStatus(ok, text, version) {
  const pill = $('#service-status');
  pill.className = 'status-pill ' + (ok ? 'status-ok' : 'status-bad');
  $('#service-status-text').textContent = text;
  if (version) $('#service-version').textContent = version;
}

// ─────────────────────────────────────────────────────────────
// ④ 导航与页面状态
// ─────────────────────────────────────────────────────────────
const state = {
  page: 'overview',
  script: 'ops',
  command: 'test',
  auditEntries: [],
  clients: [],
  report: null,
  inspect: null,
  busy: false
};
const PAGE_LOADERS = { overview: loadOverview, audit: loadAudit, config: loadConfig, report: renderReport, clients: loadClients, ops: updatePreview };

function showPage(page) {
  if (!PAGE_LOADERS[page]) return;
  state.page = page;
  $$('.page').forEach(section => { section.hidden = section.dataset.page !== page; });
  $$('.nav-item').forEach(button => {
    const active = button.dataset.page === page;
    button.classList.toggle('is-active', active);
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  });
  PAGE_LOADERS[page]();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

async function refreshCurrent() {
  if (state.busy) return;
  await Promise.allSettled([checkService(), PAGE_LOADERS[state.page]()]);
  toast('数据已刷新', 'success');
}

async function checkService() {
  try {
    const health = await api('/api/health');
    setServiceStatus(health && health.ok !== false, health && health.ok !== false ? '服务正常' : '服务异常', health && health.version);
  } catch (err) {
    setServiceStatus(false, USE_MOCK ? 'Mock 模式' : '服务未连接');
  }
}

// ─────────────────────────────────────────────────────────────
// ⑤ 五个页面渲染函数
// ─────────────────────────────────────────────────────────────

/** 1) 概览：配置状态 / 纳管主机 / 最近操作 */
async function loadOverview() {
  const [configResult, auditResult] = await Promise.allSettled([api('/api/config'), api('/api/audit')]);
  const config = configResult.status === 'fulfilled' ? configResult.value : null;
  const audit = auditResult.status === 'fulfilled' ? auditResult.value : null;
  const entries = normalizeAudit(audit);

  const cards = [];
  cards.push(`
    <article class="card stat-card" style="--accent:#4f46e5;--accent-soft:#eef2ff">
      <span class="stat-label">配置状态</span>
      <div class="stat-value">${config ? '已加载' : '不可用'}</div>
      <p class="stat-desc">${esc(config ? config.env_file : '无法读取 /api/config，请检查服务')}</p>
      <span class="stat-icon" aria-hidden="true"><svg viewBox="0 0 20 20" width="17" height="17"><path d="M3 5h14v10H3zM6 8h8M6 11h5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg></span>
    </article>`);
  cards.push(`
    <article class="card stat-card" style="--accent:#0d9488;--accent-soft:#f0fdfa">
      <span class="stat-label">纳管主机</span>
      <div class="stat-value">${config ? esc(config.host_count ?? (config.hosts || []).length) : '—'}</div>
      <p class="stat-desc">${config && config.hosts && config.hosts.length ? esc(config.hosts.map(h => h.name || h.host).join('、')) : '暂无主机清单'}</p>
      <span class="stat-icon" aria-hidden="true"><svg viewBox="0 0 20 20" width="17" height="17"><rect x="3" y="4" width="14" height="5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><rect x="3" y="11" width="14" height="5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></span>
    </article>`);
  cards.push(`
    <article class="card stat-card" style="--accent:#d97706;--accent-soft:#fffbeb">
      <span class="stat-label">严格主机密钥校验</span>
      <div class="stat-value">${config ? (config.strict_host_key ? '已开启' : '未开启') : '—'}</div>
      <p class="stat-desc">${config && config.strict_host_key ? 'RejectPolicy：仅信任已知主机' : '默认 AutoAddPolicy，生产建议开启'}</p>
      <span class="stat-icon" aria-hidden="true"><svg viewBox="0 0 20 20" width="17" height="17"><path d="M10 2.5 4 5v4.3c0 3.4 2.4 6.4 6 7.2 3.6-.8 6-3.8 6-7.2V5l-6-2.5Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7.5 10l1.8 1.8 3.4-3.6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg></span>
    </article>`);
  cards.push(`
    <article class="card stat-card" style="--accent:#16a34a;--accent-soft:#dcfce7">
      <span class="stat-label">审计记录</span>
      <div class="stat-value">${entries.length}</div>
      <p class="stat-desc">所有执行均已脱敏并记录到 JSONL</p>
      <span class="stat-icon" aria-hidden="true"><svg viewBox="0 0 20 20" width="17" height="17"><path d="M5 2.5h7l3 3V17H5z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7.5 10h5M7.5 13h5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg></span>
    </article>`);
  $('#overview-cards').innerHTML = cards.join('');

  const recent = entries.slice(0, 5);
  $('#overview-recent').innerHTML = recent.length ? recent.map(entry => `
    <div class="recent-item">
      <time datetime="${esc(entry.ts)}">${esc(formatTime(entry.ts))}</time>
      <code title="${esc(entry.command)}">${esc(entry.command || entry.event || '—')}</code>
      <span class="badge ${entry.ok ? 'badge-safe' : 'badge-danger'}">${entry.ok ? '成功' : '失败'} · ${esc(entry.exit_code ?? '—')}</span>
    </div>`).join('') : '<p class="empty-state">暂无审计记录。</p>';
}

/** 2) 运维操作：动态表单 + 执行结果 + 409 确认流程 */
function populateCommands() {
  const select = $('#ops-command');
  const list = COMMANDS[state.script] || [];
  if (!list.some(item => item.id === state.command)) state.command = list[0] ? list[0].id : '';
  select.innerHTML = list.map(item => `<option value="${esc(item.id)}">${esc(item.label)}</option>`).join('');
  select.value = state.command;
  $('#ops-script-hint').textContent = SCRIPTS[state.script].hint;
  updateCommandHint();
  buildFields();
}

function updateCommandHint() {
  const def = currentDef();
  $('#ops-command-hint').textContent = def ? def.hint : '';
}

function renderField(field, common) {
  const id = `${common ? 'common' : 'cmd'}-${field.key}`;
  const required = field.required ? ' is-required' : '';
  const hint = field.hint ? `<p class="field-hint">${esc(field.hint)}</p>` : '';
  const label = `<label for="${esc(id)}">${esc(field.label)}</label>`;
  let control;
  if (field.type === 'select') {
    const options = field.options.map(opt => {
      const value = typeof opt === 'string' ? opt : opt.value;
      const text = typeof opt === 'string' ? opt : opt.label;
      return `<option value="${esc(value)}"${(field.default || '') === value ? ' selected' : ''}>${esc(text || '（默认）')}</option>`;
    }).join('');
    control = `<select id="${esc(id)}" data-key="${esc(field.key)}">${options}</select>`;
  } else if (field.type === 'checkbox') {
    control = `<label class="badge ${field.danger ? 'badge-warn' : 'badge-neutral'}" for="${esc(id)}" style="align-self:flex-start;padding:6px 10px">
        <input type="checkbox" id="${esc(id)}" data-key="${esc(field.key)}" style="width:auto;min-height:0;margin-right:6px">${esc(field.label)}</label>`;
  } else {
    const inputType = field.type === 'number' ? 'number' : 'text';
    control = `<input type="${inputType}" id="${esc(id)}" data-key="${esc(field.key)}" value="${esc(field.default || '')}" placeholder="${esc(field.placeholder || '')}" autocomplete="off">`;
  }
  return `<div class="field${required}">${field.type === 'checkbox' ? control : label + control}${hint}</div>`;
}

function buildFields() {
  const def = currentDef();
  if (!def) return;
  $('#ops-fields').innerHTML = (def.fields || []).map(field => renderField(field, false)).join('') || '<p class="muted">该子命令无需额外参数。</p>';
  const extra = SCRIPT_EXTRA_FIELDS[state.script] || [];
  $('#ops-common-fields').innerHTML = [...extra, ...COMMON_FIELDS].map(field => renderField(field, true)).join('');
  updatePreview();
}

function updatePreview() {
  const def = currentDef();
  const values = collectValues();
  const args = buildArgs(def, values);
  const preview = `python -m opsforge.cli.${state.script} ${args.join(' ')}`.trim();
  $('#cmd-preview').textContent = preview;
  $('#ops-risk-badge').hidden = !isMutating(def, values, args);
}

async function runCommand(event) {
  event.preventDefault();
  if (state.busy) return;
  const def = currentDef();
  if (!def) { toast('请先选择有效的子命令', 'warn'); return; }

  const values = collectValues();
  const missing = (def.fields || []).filter(f => f.required && !values[f.key] && f.type !== 'checkbox');
  if (missing.length) {
    toast(`请填写必填参数：${missing.map(f => f.label).join('、')}`, 'warn');
    const first = $('#cmd-' + missing[0].key);
    if (first) first.focus();
    return;
  }

  const args = buildArgs(def, values);
  const payload = { script: state.script, command: def.cmd, args };
  const preview = $('#cmd-preview').textContent;
  const danger = isMutating(def, values, args);

  // 目录已标注的变更类操作：先弹窗确认，确认后才以 confirmed:true 发送（不自动注入 --force）
  if (danger) {
    const agreed = await confirmModal({
      title: '变更操作确认',
      message: `「${def.label}」会修改目标主机或平台状态。请确认目标范围与执行窗口，执行记录将写入审计日志。`,
      detail: preview,
      confirmText: '确认执行'
    });
    if (!agreed) { toast('已取消执行', 'info'); return; }
    payload.confirmed = true;
  }

  setBusy(true);
  try {
    const envelope = await postRun(payload, false, preview);
    if (envelope) {
      renderRunResult(envelope);
      toast(envelope.ok === false ? '执行失败，请查看结果详情' : '执行完成', envelope.ok === false ? 'error' : 'success');
      if (state.page === 'audit') loadAudit();
    }
  } catch (err) {
    $('#run-summary').className = 'badge badge-danger';
    $('#run-summary').textContent = '请求失败';
    $('#run-result').innerHTML = `<p class="notice notice-danger">${esc(err.message)}</p>`;
    toast(err.message, 'error');
  } finally {
    setBusy(false);
  }
}

/** 先尝试执行；命中后端 409 needs_confirmation 时弹窗并带 confirmed:true 重发（最多重发一次） */
async function postRun(payload, retried, preview) {
  try {
    return await api('/api/run', { method: 'POST', body: payload });
  } catch (err) {
    if (err.status === 409 && err.payload && err.payload.needs_confirmation && !retried) {
      const agreed = await confirmModal({
        title: '危险操作 · 服务端拦截',
        message: err.payload.hint || '服务端判定该操作为危险操作，请确认后继续。',
        detail: preview,
        confirmText: '确认并重发'
      });
      if (!agreed) { toast('已取消执行', 'info'); return null; }
      return postRun({ ...payload, confirmed: true }, true, preview);
    }
    throw err;
  }
}

function setBusy(busy) {
  state.busy = busy;
  $('#btn-run').disabled = busy;
  $('#btn-run-label').textContent = busy ? '执行中…' : '执行命令';
}

function renderRunResult(envelope) {
  const ok = envelope.ok !== false;
  const meta = envelope.meta || {};
  $('#run-summary').className = 'badge ' + (ok ? 'badge-safe' : 'badge-danger');
  $('#run-summary').textContent = ok ? `成功 · ${envelope.exit_code ?? 0}` : `失败 · ${envelope.exit_code ?? 1}`;

  const blocks = [`<div class="result-metrics">
    <div class="result-metric"><span>schema</span><strong>${esc(envelope.schema || '—')}</strong></div>
    <div class="result-metric"><span>command</span><strong>${esc(envelope.command || '—')}</strong></div>
    <div class="result-metric"><span>exit_code</span><strong>${esc(envelope.exit_code ?? '—')}</strong></div>
    <div class="result-metric"><span>elapsed_ms</span><strong>${esc(meta.elapsed_ms ?? '—')}</strong></div>
  </div>`];

  if (envelope.error) {
    blocks.push(`<p class="notice notice-danger"><strong>${esc(envelope.error.type || 'Error')}</strong>：${esc(envelope.error.message || '')}</p>`);
  }

  const data = envelope.data;
  if (Array.isArray(data)) blocks.push(renderHostResults(data));
  else if (data && Array.isArray(data.results)) {
    blocks.push(`<p class="muted">批量汇总：成功 ${esc(data.succeeded ?? '—')} / 总数 ${esc(data.total ?? '—')}</p>`);
    blocks.push(renderHostResults(data.results));
  } else if (data !== null && data !== undefined) {
    blocks.push(`<pre class="code-block">${esc(JSON.stringify(data, null, 2))}</pre>`);
  }
  $('#run-result').innerHTML = blocks.join('');
}

function renderHostResults(results) {
  if (!results.length) return '<p class="empty-state">未返回主机结果。</p>';
  const rows = results.map(item => `
    <tr>
      <td>${esc(item.host || '—')}</td><td>${esc(item.target || '—')}</td>
      <td class="${item.ok ? 'ok-yes' : 'ok-no'}">${item.ok ? '成功' : '失败'}</td>
      <td>${esc(item.exit_code ?? '—')}</td><td>${esc(item.elapsed_ms ?? '—')} ms</td>
      <td class="cell-truncate"><code>${esc(item.command || '—')}</code></td>
    </tr>`).join('');
  const logs = results.filter(item => item.stdout || item.stderr || item.error).map((item, index) => `
    <details class="log-details"${index === 0 ? ' open' : ''}>
      <summary>${esc(item.host || '主机')} · 输出详情</summary>
      <pre>${esc([item.stdout, item.stderr, item.error].filter(Boolean).join('\n'))}</pre>
    </details>`).join('');
  return `<table class="result-table"><thead><tr><th>主机</th><th>目标</th><th>结果</th><th>退出码</th><th>耗时</th><th>命令（脱敏）</th></tr></thead><tbody>${rows}</tbody></table>${logs}`;
}

/** 3) 巡检报告：评分环 + 等级徽章 + 异常项 */
function levelClass(level, score) {
  const text = String(level || '');
  if (/健康/.test(text)) return 'level-healthy';
  if (/关注|警告|warn/i.test(text)) return 'level-warning';
  if (/异常|危险|critical/i.test(text)) return 'level-critical';
  return score >= 90 ? 'level-healthy' : (score >= 70 ? 'level-warning' : 'level-critical');
}

function ringColors(className) {
  if (className === 'level-healthy') return ['#4ade80', '#16a34a'];
  if (className === 'level-warning') return ['#fbbf24', '#d97706'];
  return ['#fb7185', '#dc2626'];
}

function renderReport() {
  const report = state.report;
  if (!report) {
    $('#report-content').innerHTML = `<div class="card empty-card">
      <svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true"><path d="M10 38V22m9 16V12m10 26V26m9 12V17" fill="none" stroke="#94a3b8" stroke-width="3" stroke-linecap="round"/></svg>
      <h2>尚未生成巡检报告</h2>
      <p class="muted">点击「执行巡检」，对纳管主机采集 CPU / 内存 / 磁盘 / 负载 / 容器等指标。</p>
    </div>`;
    return;
  }

  const score = Math.max(0, Math.min(100, Number(report.score) || 0));
  const level = report.level || (score >= 90 ? '健康' : score >= 70 ? '需关注' : '异常');
  const lvl = levelClass(level, score);
  const [from, to] = ringColors(lvl);
  const radius = 82;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - score / 100);
  const findings = Array.isArray(report.findings) ? [...report.findings] : [];
  findings.sort((a, b) => (a.severity === 'high' ? 0 : 1) - (b.severity === 'high' ? 0 : 1));

  const ring = `<svg class="score-ring" viewBox="0 0 200 200" role="img" aria-label="健康评分 ${score} 分，等级 ${esc(level)}">
    <defs><linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient></defs>
    <circle class="ring-track" cx="100" cy="100" r="${radius}" fill="none" stroke-width="14"/>
    <circle class="ring-progress" cx="100" cy="100" r="${radius}" fill="none" stroke="url(#ringGrad)" stroke-width="14"
      stroke-linecap="round" stroke-dasharray="${circumference.toFixed(2)}" stroke-dashoffset="${circumference.toFixed(2)}"
      data-offset="${offset.toFixed(2)}" transform="rotate(-90 100 100)"/>
    <text class="score-num" x="100" y="100" text-anchor="middle" dominant-baseline="central">${score}</text>
    <text class="score-unit" x="100" y="128" text-anchor="middle">健康评分 / 100</text>
  </svg>`;

  const findingItems = findings.length ? findings.map(item => {
    const high = item.severity === 'high';
    return `<li class="finding${high ? ' is-high' : ''}">
      <span class="badge ${high ? 'badge-high' : 'badge-warning'}">${high ? '高危' : '关注'}</span>
      <div>
        <div class="finding-head">
          <span class="finding-host">${esc(item.host || '—')}</span>
          <span class="finding-metric">${esc(METRIC_LABELS[item.metric] || item.metric || '指标')}</span>
          <span class="finding-value">${esc(item.value || '—')}</span>
        </div>
        <p class="finding-message">${esc(item.message || '')}</p>
        <p class="finding-suggestion">${esc(item.suggestion || '暂无建议')}</p>
      </div>
    </li>`;
  }).join('') : '<li class="all-clear">未发现异常项，各指标处于健康水位。</li>';

  const inspectResults = (state.inspect && Array.isArray(state.inspect.data)) ? state.inspect.data : [];
  const hostChips = inspectResults.length ? `
    <div class="card"><div class="card-head"><h2>巡检主机</h2><span class="badge badge-neutral">${inspectResults.length} 台</span></div>
      <ul class="host-chips">${inspectResults.map(item => `<li class="host-chip ${item.ok ? 'is-ok' : 'is-fail'}"><span>${esc(item.host || item.target || '主机')}</span><small>${esc(item.target || '')}</small></li>`).join('')}</ul>
    </div>` : '';

  $('#report-content').innerHTML = `
    <div class="report-top">
      <div class="card score-card">${ring}<p class="score-caption">生成时间 ${esc(formatTime(report.generated_at))}</p></div>
      <div class="card report-detail">
        <div class="level-line"><h2>整体健康等级</h2><span class="level-badge ${lvl}">${esc(level)}</span></div>
        <p class="report-summary">基于 ${esc(report.host_count ?? '—')} 台主机的磁盘、内存、负载、连通性及容器/集群状态计算；共发现 ${esc(report.finding_count ?? findings.length)} 项异常，起始 100 分按阈值逐项扣减。</p>
        <div class="metric-row">
          <div class="metric-tile"><span>纳管主机</span><strong>${esc(report.host_count ?? '—')}</strong><small>台</small></div>
          <div class="metric-tile"><span>异常项</span><strong>${esc(report.finding_count ?? findings.length)}</strong><small>项</small></div>
          <div class="metric-tile"><span>高危项</span><strong>${findings.filter(f => f.severity === 'high').length}</strong><small>项</small></div>
        </div>
      </div>
    </div>
    ${hostChips}
    <div class="card"><div class="card-head"><h2>异常项与处置建议</h2><span class="badge badge-neutral">按严重度排序</span></div>
      <ul class="finding-list">${findingItems}</ul>
    </div>`;

  requestAnimationFrame(() => {
    const progress = $('#report-content .ring-progress');
    if (progress) progress.style.strokeDashoffset = progress.dataset.offset;
  });
}

async function runAnalyze() {
  const button = $('#btn-analyze');
  button.disabled = true;
  button.textContent = '巡检中…';
  try {
    // 数据流：先经 /api/run 执行 `ops inspect --json` 采集各主机结果，
    // 再把 results 交给 /api/analyze 评分（两接口契约不变：run 返回 envelope、analyze 返回 HealthReport）。
    const envelope = await api('/api/run', {
      method: 'POST',
      body: { script: 'ops', args: ['inspect'], command: 'ops.inspect' }
    });
    const results = envelope && Array.isArray(envelope.data) ? envelope.data : [];
    if (!results.length) {
      throw new Error((envelope && envelope.error && envelope.error.message) || '巡检未返回任何主机结果，请检查 .env 中的 SSH_HOSTS 配置。');
    }
    state.inspect = envelope;
    state.report = await api('/api/analyze', { method: 'POST', body: { results } });
    renderReport();
    toast(`巡检完成：${state.report.level || '—'} · ${state.report.score ?? '—'} 分（${state.report.host_count ?? results.length} 台主机）`, 'success');
  } catch (err) {
    toast(`巡检失败：${err.message}`, 'error');
  } finally {
    button.disabled = false;
    button.textContent = '执行巡检';
  }
}

/** 3.5) 客户管理：多客户档案 + 一键巡检 / 生成报告 */
async function loadClients() {
  const body = $('#clients-body');
  try {
    const data = await api('/api/clients');
    state.clients = (data && data.clients) || [];
    renderClients();
  } catch (err) {
    body.innerHTML = `<tr><td colspan="5" class="notice notice-danger">加载失败：${esc(err.message)}</td></tr>`;
    $('#clients-count').textContent = '加载失败';
  }
}

function renderClients() {
  const body = $('#clients-body');
  const list = state.clients || [];
  $('#clients-count').textContent = `${list.length} 个客户`;
  if (!list.length) {
    body.innerHTML = '<tr><td colspan="5" class="muted">尚未登记客户。填写上方表单，或执行 <code>service_ops clients add</code>。</td></tr>';
    return;
  }
  body.innerHTML = list.map(item => `
    <tr>
      <td><strong>${esc(item.name)}</strong></td>
      <td class="cell-truncate"><code>${esc(item.env_file || '—')}</code></td>
      <td>${esc(item.note || '—')}</td>
      <td>${esc(formatTime(item.created_at))}</td>
      <td>
        <button type="button" class="link-btn" data-client-action="inspect" data-client="${esc(item.name)}">巡检</button>
        <button type="button" class="link-btn" data-client-action="report" data-client="${esc(item.name)}">生成报告</button>
        <button type="button" class="link-btn" data-client-action="delete" data-client="${esc(item.name)}">移除</button>
      </td>
    </tr>`).join('');
}

async function addClient(event) {
  event.preventDefault();
  const name = $('#client-name').value.trim();
  const env_file = $('#client-env').value.trim();
  const note = $('#client-note').value.trim();
  if (!name || !env_file) { toast('请填写客户名称与 .env 路径', 'warn'); return; }
  try {
    await api('/api/clients', { method: 'POST', body: { name, env_file, note } });
    $('#client-form').reset();
    toast(`已登记客户：${name}`, 'success');
    loadClients();
  } catch (err) {
    toast(err.message, 'error');
  }
}

function renderClientResult(name, envelope) {
  const card = $('#client-result-card');
  card.hidden = false;
  const badge = $('#client-result-badge');
  const data = (envelope && envelope.data) || {};
  const report = data.report || null;
  if (!report) {
    badge.className = 'badge badge-danger';
    badge.textContent = '执行失败';
    const message = (envelope && envelope.error && envelope.error.message) || '未返回巡检结果';
    $('#client-result').innerHTML = `<p class="notice notice-danger">${esc(message)}</p>`;
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    return;
  }
  const level = report.level || '—';
  const lvl = level === '健康' ? 'ok' : (level === '需关注' ? 'warn' : 'danger');
  badge.className = 'badge ' + (lvl === 'ok' ? 'badge-safe' : (lvl === 'warn' ? 'badge-warn' : 'badge-danger'));
  badge.textContent = `${name} · ${level} · ${report.score} 分`;
  const findings = report.findings || [];
  const items = findings.map(item => `
    <li class="finding-item">
      <div class="finding-head">
        <span class="finding-host">${esc(item.host || '—')}</span>
        <span class="finding-metric">${esc(METRIC_LABELS[item.metric] || item.metric || '指标')}</span>
        <span class="finding-value">${esc(item.value || '—')}</span>
      </div>
      <p class="finding-message">${esc(item.message || '')}</p>
      <p class="finding-suggestion">${esc(item.suggestion || '暂无建议')}</p>
    </li>`).join('');
  const pathLine = data.report_path
    ? `<p class="notice">报告已生成：<code>${esc(data.report_path)}</code></p>` : '';
  $('#client-result').innerHTML = `
    ${pathLine}
    <div class="metric-row">
      <div class="metric-tile"><span>客户</span><strong>${esc(name)}</strong></div>
      <div class="metric-tile"><span>健康分</span><strong>${esc(report.score)}</strong><small>/ 100</small></div>
      <div class="metric-tile"><span>异常项</span><strong>${esc(report.finding_count ?? findings.length)}</strong><small>项</small></div>
      <div class="metric-tile"><span>等级</span><strong>${esc(level)}</strong></div>
    </div>
    <ul class="finding-list">${items || '<li class="all-clear">未发现异常项，各指标处于健康水位。</li>'}</ul>`;
  card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function runClientAction(action, name) {
  if (action === 'delete') {
    const okay = await confirmModal({
      title: '移除客户登记',
      message: `确认移除客户「${name}」的登记？只删除档案条目，不会删除其 .env 文件，也不影响目标主机。`,
      confirmText: '确认移除'
    });
    if (!okay) return;
    try {
      await api('/api/clients/delete', { method: 'POST', body: { name } });
      toast('已移除登记', 'success');
      loadClients();
    } catch (err) {
      toast(err.message, 'error');
    }
    return;
  }
  const args = action === 'report' ? ['report', '--client', name] : ['inspect', '--client', name];
  try {
    const envelope = await api('/api/run', {
      method: 'POST',
      body: { script: 'service_ops', command: `service_ops.${action}`, args }
    });
    renderClientResult(name, envelope);
    if (action === 'report') toast(`已生成 ${name} 的巡检报告`, 'success');
  } catch (err) {
    if (err.payload && err.payload.needs_confirmation) {
      toast(err.message || '该操作需要确认', 'warn');
      return;
    }
    renderClientResult(name, { ok: false, error: { message: err.message } });
  }
}

/** 4) 审计日志：表格 + 关键字过滤 + 刷新 */
function normalizeAudit(payload) {
  if (Array.isArray(payload)) return payload;
  if (payload && Array.isArray(payload.entries)) return payload.entries;
  return [];
}

function renderAudit() {
  const keyword = ($('#audit-filter').value || '').trim().toLowerCase();
  const entries = keyword ? state.auditEntries.filter(entry =>
    Object.values(entry).join(' ').toLowerCase().includes(keyword)) : state.auditEntries;
  $('#audit-count').textContent = `${entries.length} 条${keyword ? '（已过滤）' : ''}`;

  if (!entries.length) {
    $('#audit-body').innerHTML = `<tr><td colspan="8" class="muted">${state.auditEntries.length ? '没有匹配的记录。' : '暂无审计记录。'}</td></tr>`;
    return;
  }
  $('#audit-body').innerHTML = entries.map(entry => `
    <tr>
      <td>${esc(formatTime(entry.ts))}</td>
      <td><code>${esc(entry.event || '—')}</code></td>
      <td>${esc(entry.script || '—')}</td>
      <td class="cell-truncate"><code title="${esc(entry.command || '')}">${esc(entry.command || '—')}</code></td>
      <td class="${entry.ok ? 'ok-yes' : 'ok-no'}">${entry.ok ? '成功' : '失败'}</td>
      <td>${esc(entry.exit_code ?? '—')}</td>
      <td>${esc(entry.elapsed_ms ?? '—')} ms</td>
      <td>${(entry.targets || []).length ? `<span class="tag-list">${entry.targets.map(t => `<span class="mini-tag">${esc(t)}</span>`).join('')}</span>` : '—'}</td>
    </tr>`).join('');
}

async function loadAudit() {
  try {
    state.auditEntries = normalizeAudit(await api('/api/audit'));
    renderAudit();
  } catch (err) {
    $('#audit-body').innerHTML = `<tr><td colspan="8" class="notice notice-danger">${esc(err.message)}</td></tr>`;
    $('#audit-count').textContent = '加载失败';
  }
}

/** 5) 配置管理：脱敏 ConfigView + .env 脱敏原文 */
async function loadConfig() {
  try {
    const config = await api('/api/config');
    $('#config-source').textContent = config.env_file || '—';
    $('#config-summary').innerHTML = `
      <div class="metric-tile"><span>配置文件</span><strong>${esc(config.env_file || '—')}</strong></div>
      <div class="metric-tile"><span>纳管主机</span><strong>${esc(config.host_count ?? (config.hosts || []).length)}</strong><small>台</small></div>
      <div class="metric-tile"><span>严格主机密钥校验</span><strong>${config.strict_host_key ? '开启' : '关闭'}</strong></div>
      <div class="metric-tile"><span>凭据回显</span><strong>已禁用</strong><small>仅显示认证类型</small></div>`;

    const hosts = Array.isArray(config.hosts) ? config.hosts : [];
    $('#config-hosts').innerHTML = hosts.length ? hosts.map(host => `
      <tr>
        <td><strong>${esc(host.name || '—')}</strong></td>
        <td><code>${esc(host.host || '—')}</code></td>
        <td>${esc(host.port ?? '—')}</td>
        <td>${esc(host.user || '—')}</td>
        <td><span class="badge badge-neutral">${esc(host.auth || 'none')}</span></td>
      </tr>`).join('') : '<tr><td colspan="5" class="muted">未识别到主机清单。</td></tr>';
  } catch (err) {
    $('#config-source').textContent = '不可用';
    $('#config-summary').innerHTML = `<p class="notice notice-danger">${esc(err.message)}</p>`;
    $('#config-hosts').innerHTML = '<tr><td colspan="5" class="muted">配置加载失败。</td></tr>';
  }
}

async function showRawConfig() {
  const card = $('#config-raw-card');
  card.hidden = false;
  $('#config-raw-text').textContent = '加载中…';
  try {
    const result = await api('/api/config/raw');
    $('#config-raw-text').textContent = defensiveRedact(result && result.text);
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } catch (err) {
    $('#config-raw-text').textContent = `读取失败：${err.message}`;
    toast(err.message, 'error');
  }
}

// ─────────────────────────────────────────────────────────────
// ⑥ 确认弹窗与 toast
// ─────────────────────────────────────────────────────────────
let confirmResolver = null;
let previousFocus = null;

function confirmModal({ title, message, detail, confirmText = '确认执行' }) {
  return new Promise(resolve => {
    confirmResolver = resolve;
    previousFocus = document.activeElement;
    $('#confirm-title').textContent = title;
    $('#confirm-message').textContent = message;
    $('#confirm-ok').textContent = confirmText;
    const detailEl = $('#confirm-detail');
    if (detail) { detailEl.textContent = detail; detailEl.hidden = false; }
    else { detailEl.textContent = ''; detailEl.hidden = true; }
    $('#confirm-modal').hidden = false;
    $('#confirm-ok').focus();
  });
}

function closeConfirm(result) {
  const modal = $('#confirm-modal');
  if (modal.hidden) return;
  modal.hidden = true;
  const resolve = confirmResolver;
  confirmResolver = null;
  if (resolve) resolve(result);
  if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus();
}

function toast(message, type = 'info') {
  const region = $('#toast-region');
  const item = document.createElement('div');
  item.className = `toast toast-${['success', 'error', 'warn', 'info'].includes(type) ? type : 'info'}`;
  item.innerHTML = '<span class="toast-dot" aria-hidden="true"></span>';
  const text = document.createElement('span');
  text.textContent = message;
  item.appendChild(text);
  item.addEventListener('click', () => dismissToast(item));
  region.appendChild(item);
  while (region.children.length > 4) region.removeChild(region.firstChild);
  setTimeout(() => dismissToast(item), 4500);
}

function dismissToast(item) {
  if (!item || item.classList.contains('is-leaving')) return;
  item.classList.add('is-leaving');
  setTimeout(() => item.remove(), 260);
}

// ─────────────────────────────────────────────────────────────
// ⑦ 事件绑定与初始化
// ─────────────────────────────────────────────────────────────
function bindEvents() {
  $$('.nav-item').forEach(button => button.addEventListener('click', () => showPage(button.dataset.page)));
  $$('[data-goto]').forEach(button => button.addEventListener('click', () => showPage(button.dataset.goto)));

  $('#btn-refresh').addEventListener('click', refreshCurrent);
  $('#btn-overview-analyze').addEventListener('click', () => { showPage('report'); runAnalyze(); });
  $('#btn-overview-ops').addEventListener('click', () => showPage('ops'));
  $('#btn-analyze').addEventListener('click', runAnalyze);

  $('#btn-audit-refresh').addEventListener('click', loadAudit);
  $('#audit-filter').addEventListener('input', renderAudit);

  $('#btn-clients-refresh').addEventListener('click', loadClients);
  $('#client-form').addEventListener('submit', addClient);
  $('#clients-body').addEventListener('click', event => {
    const button = event.target.closest('[data-client-action]');
    if (button) runClientAction(button.dataset.clientAction, button.dataset.client);
  });

  $('#btn-config-raw').addEventListener('click', showRawConfig);
  $('#btn-config-raw-hide').addEventListener('click', () => { $('#config-raw-card').hidden = true; });

  $('#ops-script').addEventListener('change', event => {
    state.script = event.target.value;
    state.command = (COMMANDS[state.script] || [])[0] ? COMMANDS[state.script][0].id : '';
    populateCommands();
  });
  $('#ops-command').addEventListener('change', event => {
    state.command = event.target.value;
    updateCommandHint();
    buildFields();
  });
  $('#ops-fields').addEventListener('input', updatePreview);
  $('#ops-fields').addEventListener('change', updatePreview);
  $('#ops-common-fields').addEventListener('input', updatePreview);
  $('#ops-common-fields').addEventListener('change', updatePreview);
  $('#ops-form').addEventListener('submit', runCommand);
  $('#btn-run-reset').addEventListener('click', () => {
    $('#ops-form').reset();
    buildFields();
    $('#run-result').innerHTML = '<p class="empty-state">填写参数后点击「执行命令」，结果将以 JSON envelope 展示。</p>';
    $('#run-summary').className = 'badge badge-neutral';
    $('#run-summary').textContent = '尚未执行';
  });

  $('#confirm-ok').addEventListener('click', () => closeConfirm(true));
  $('#confirm-cancel').addEventListener('click', () => closeConfirm(false));
  $('#confirm-modal').addEventListener('click', event => { if (event.target.id === 'confirm-modal') closeConfirm(false); });
  document.addEventListener('keydown', event => {
    const modal = $('#confirm-modal');
    if (modal.hidden) return;
    if (event.key === 'Escape') { closeConfirm(false); return; }
    // 简易焦点陷阱：弹窗打开时 Tab 只在取消/确认两个按钮间循环
    if (event.key === 'Tab') {
      const buttons = [$('#confirm-cancel'), $('#confirm-ok')];
      const index = buttons.indexOf(document.activeElement);
      if (event.shiftKey) { event.preventDefault(); buttons[index === 1 ? 0 : 1].focus(); }
      else if (index === 1) { event.preventDefault(); buttons[0].focus(); }
      else if (index === -1) { event.preventDefault(); buttons[1].focus(); }
    }
  });
}

function init() {
  $('#ops-script').innerHTML = Object.entries(SCRIPTS).map(([key, item]) =>
    `<option value="${esc(key)}">${esc(item.label)}</option>`).join('');
  $('#ops-script').value = state.script;
  populateCommands();
  bindEvents();
  showPage('overview');
  checkService();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();
