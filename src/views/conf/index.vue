<template>
  <div class="conf-page">
    <!-- 顶部操作条 -->
    <header class="page-head">
      <HintTip v-if="hostMode" label="宿主机直连" title="宿主机直连模式" :width="400">
        「校验」「上线并重载」「启动 / 停止」均直接作用于宿主机 nginx 进程，配置读写也会落到宿主机文件。
        请在「路径设置」中填写宿主机 nginx 安装目录并使用「自动检测」识别可执行文件与 nginx.conf。
      </HintTip>
      <span class="target-label">目标</span>
      <button
        v-if="auth.isSuper"
        class="path-chip"
        :class="{ empty: !paths.nginxDir }"
        :title="!pathsLoaded ? '正在读取 nginx 路径' : paths.nginxDir ? `nginx 安装目录：${paths.nginxDir}，点击修改` : '点击设置 nginx 安装目录'"
        @click="pathVisible = true"
      >
        <span class="path-text">{{ !pathsLoaded ? '正在读取…' : paths.nginxDir || '未设置，点击选择' }}</span>
      </button>
      <span
        v-else
        class="path-chip static"
        :class="{ empty: !paths.nginxDir }"
        :title="!pathsLoaded ? '正在读取 nginx 路径' : paths.nginxDir ? `nginx 安装目录：${paths.nginxDir}` : '未设置 nginx 安装目录，请联系超级管理员'"
      >
        <span class="path-text">{{ !pathsLoaded ? '正在读取…' : paths.nginxDir || '未设置' }}</span>
      </span>
      <el-button link size="small" class="copy-dir" @click="copyDirPath">复制</el-button>
      <HintText
        v-if="dirty"
        tone="warning"
        title="手动修改只在上线时写入 nginx 文件，不会回写反向代理、参数等配置项"
      >
        临时修改未上线
      </HintText>

      <div class="grow" />

      <el-button :loading="checking" :disabled="genLoading" @click="doCheck">校验配置</el-button>
      <span class="head-sep" aria-hidden="true" />
      <el-button
        type="primary"
        :loading="saving"
        :disabled="genLoading || !paths.nginxPath || !checkValid"
        :title="!checkValid ? '请先校验配置，校验通过后才能上线并重载' : undefined"
        @click="doSaveAndReload"
      >
        上线并重载
      </el-button>

      <el-dropdown trigger="click" @command="onMoreCommand">
        <el-button>
          更多
          <el-icon><ArrowDown /></el-icon>
        </el-button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="save" :disabled="genLoading || !paths.nginxPath || !checkValid">仅上线（不重载）</el-dropdown-item>
            <el-dropdown-item command="reload">只重载</el-dropdown-item>
            <el-dropdown-item command="start" :disabled="nginxRunning" divided>启动 nginx</el-dropdown-item>
            <el-dropdown-item command="stop" :disabled="!nginxRunning">停止 nginx</el-dropdown-item>
            <el-dropdown-item v-if="auth.isSuper" command="paths" divided>路径设置</el-dropdown-item>
            <el-dropdown-item command="refresh">{{ mode === 'gen' ? '重新生成' : '重新读取' }}</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </header>

    <!-- 工作区 -->
    <div class="workspace">
      <aside class="panel file-pane">
        <div class="pane-hd">
          <span class="hd-title">配置文件</span>
          <span class="count">{{ fileItems.length }}</span>
        </div>
        <div class="file-list">
          <div class="file-group">主配置</div>
          <button
            type="button"
            class="file-item"
            :class="{ active: activeName === MAIN_NAME }"
            :title="MAIN_NAME"
            @click="activeName = MAIN_NAME"
          >
            <el-icon class="fi-icon"><Document /></el-icon>
            <span class="fi-name">{{ MAIN_NAME }}</span>
            <span class="fi-tag">主</span>
          </button>

          <template v-if="currentFiles.length">
            <div class="file-group">conf.d · {{ currentFiles.length }}</div>
            <button
              v-for="item in currentFiles"
              :key="item.name"
              type="button"
              class="file-item"
              :class="{ active: item.name === activeName }"
              :title="item.name"
              @click="activeName = item.name"
            >
              <el-icon class="fi-icon"><Document /></el-icon>
              <span class="fi-name">{{ item.name }}</span>
              <span class="fi-meta">{{ lineCount(item.conf) }}</span>
            </button>
          </template>
        </div>
      </aside>

      <section class="panel editor-pane">
        <div class="editor-hd">
          <div class="file-now">
            <span class="fn">{{ activeName }}</span>
            <MetaChip>{{ activeName === MAIN_NAME ? '主配置' : 'conf.d' }}</MetaChip>
            <MetaChip v-if="mode === 'gen' && !tempEdit" muted>只读预览</MetaChip>
          </div>

          <div class="grow" />

          <template v-if="mode === 'gen'">
            <el-button v-if="!tempEdit" size="small" :disabled="genLoading" @click="tempEdit = true">
              临时编辑
            </el-button>
            <el-button v-else size="small" @click="exitTempEdit">退出</el-button>
          </template>

          <el-checkbox v-model="decompose" size="small" :disabled="tempEdit" @change="onDecomposeChange">
            按域名拆分
          </el-checkbox>

          <SegmentedSwitch
            :model-value="mode"
            :tabs="MODE_TABS"
            aria-label="配置来源"
            @update:model-value="onModeSelect"
          />

          <el-button size="small" @click="copyText">复制</el-button>
        </div>

        <div v-if="mode === 'gen'" class="readonly-tip">
          <el-icon><InfoFilled /></el-icon>
          <span>
            {{
              tempEdit
                ? '当前为临时编辑，手动修改只写入当前 nginx.conf 与 conf.d，上线后仅临时生效；下次在其它配置页保存时会按数据库重新生成并覆盖。'
                : '当前为只读预览，若需修改请切换到「临时编辑」或调整系统配置重新生成。'
            }}
          </span>
        </div>

        <div
          class="editor-wrap"
          v-loading="editorLoading"
          :element-loading-text="mode === 'gen' ? '正在从数据库生成待上线配置…' : '正在读取磁盘配置…'"
        >
          <CodeEditor v-if="mode === 'gen'" v-model="currentText" height="100%" :readonly="!tempEdit" />
          <CodeEditor
            v-else
            :key="'org-' + activeName + '-' + orgVersion"
            :model-value="currentText"
            height="100%"
            readonly
          />
        </div>

        <div v-if="mode === 'org'" class="muted editor-tip">
          这里显示的是磁盘上的 nginx.conf / conf.d（宿主机直连模式下即宿主机文件），不是 nginx 进程当前已加载的配置；
          修改或回滚后需要执行「上线并重载」才会生效。
        </div>
      </section>
    </div>

    <!-- 输出（有内容才占空间） -->
    <div v-if="output" class="panel output">
      <div class="pane-hd">
        <el-icon :class="outputOk ? 'ok' : 'bad'">
          <CircleCheckFilled v-if="outputOk" />
          <CircleCloseFilled v-else />
        </el-icon>
        <span class="hd-title">{{ outputTitle }}</span>
        <StatusText variant="text" :tone="outputOk ? 'success' : 'danger'">
          {{ outputOk ? '成功' : '失败' }}
        </StatusText>
        <div class="grow" />
        <el-button link size="small" @click="output = ''">清空</el-button>
      </div>
      <pre ref="outputBox" class="terminal">{{ output }}</pre>
    </div>

    <!-- 上线注释 -->
    <el-dialog
      v-model="deployVisible"
      title="配置上线"
      width="min(460px, 92vw)"
      class="deploy-dialog"
      :close-on-click-modal="!saving"
      :close-on-press-escape="!saving"
      :show-close="!saving"
    >
      <div v-if="deployWarning" class="deploy-warning">{{ deployWarning }}</div>
      <el-form label-position="top" class="deploy-form" @submit.prevent>
        <el-form-item label="本次上线注释" :error="deployError" required>
          <el-input
            v-model="deployComment"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="例如：修复订单接口转发规则"
            @input="deployError = ''"
          />
        </el-form-item>
      </el-form>
      <div class="deploy-hint">注释会写入本次上线前生成的线上配置备份，恢复时可据此识别。</div>
      <template #footer>
        <el-button :disabled="saving" @click="deployVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="confirmDeploy">{{ deployActionText }}</el-button>
      </template>
    </el-dialog>

    <!-- 路径设置抽屉 -->
    <el-drawer v-model="pathVisible" title="nginx 路径设置" size="460px" :close-on-click-modal="true">
      <el-form label-position="top">
        <el-form-item :label="hostMode ? 'nginx 目录（宿主机）' : '安装目录'">
          <div class="drawer-inline">
            <el-input
              v-model="paths.nginxDir"
              :placeholder="hostMode ? '/usr/local/nginx 或 /www/server/nginx' : 'D:/nginx 或 /usr/local/nginx'"
              clearable
              @input="scheduleScan"
            />
            <el-button :loading="scanning" @click="scanDir({ notifySuccess: true, notifyFailure: true })">
              自动检测
            </el-button>
          </div>
          <div class="field-hint">
            {{
              hostMode
                ? '宿主机 nginx 根目录，填好后可自动识别下面两项；也可直接手动填写完整路径。'
                : 'nginx 根目录，填好后可自动识别下面两项。'
            }}
          </div>
        </el-form-item>
        <el-form-item label="nginx.conf">
          <el-input
            v-model="paths.nginxPath"
            :placeholder="hostMode ? '/usr/local/nginx/conf/nginx.conf 或 /etc/nginx/nginx.conf' : 'D:/nginx/conf/nginx.conf'"
            clearable
          />
        </el-form-item>
        <el-form-item label="可执行文件">
          <el-input
            v-model="paths.nginxExe"
            :placeholder="hostMode ? '/usr/local/nginx/sbin/nginx 或 /usr/sbin/nginx' : 'D:/nginx/nginx.exe 或 /usr/sbin/nginx'"
            clearable
          />
        </el-form-item>
      </el-form>
      <div v-if="missingDirs.length && !hostMode" class="drawer-warning">
        <HintTip tone="warning" :label="`缺少 ${missingDirsText}`" title="安装目录缺少必要目录" :width="360">
          「安装目录」下缺少 <code>{{ missingDirsText }}</code>，否则 nginx 启动或校验会失败。
        </HintTip>
      </div>
      <template #footer>
        <el-button @click="pathVisible = false">取消</el-button>
        <el-button type="primary" @click="savePaths">保存路径</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, CircleCheckFilled, CircleCloseFilled, Document, InfoFilled } from '@element-plus/icons-vue'
import CodeEditor from '@/components/CodeEditor.vue'
import HintText from '@/components/HintText.vue'
import HintTip from '@/components/HintTip.vue'
import MetaChip from '@/components/MetaChip.vue'
import SegmentedSwitch from '@/components/SegmentedSwitch.vue'
import StatusText from '@/components/StatusText.vue'
import {
  buildConfJson,
  checkConf,
  getKey,
  loadConf,
  loadOrg,
  reloadNginx,
  replaceConf,
  runNginxCmd,
  saveCmd,
  scanNginxDir,
  setDecompose,
  type ConfFile
} from '@/api/conf'
import { useNginxStatusStore } from '@/stores/nginx'
import { useAuthStore } from '@/stores/auth'

const MAIN_NAME = 'nginx.conf'
const MODE_TABS = [
  { label: '生成配置', value: 'gen' },
  { label: '磁盘文件', value: 'org' }
]

const nginx = useNginxStatusStore()
const auth = useAuthStore()
const { running: nginxRunning, hostMode } = storeToRefs(nginx)
const paths = reactive({ nginxPath: '', nginxExe: '', nginxDir: '' })
/** 路径读取完成前不要显示“未设置”，避免进页面时误闪一下空路径 */
const pathsLoaded = ref(false)
const pathVisible = ref(false)
const missingDirs = ref<string[]>([])
const missingDirsText = computed(() => missingDirs.value.map((name) => `${name}/`).join('、'))
const mode = ref<'gen' | 'org'>('gen')
const decompose = ref(false)
const activeName = ref(MAIN_NAME)
const orgVersion = ref(0)
const dirty = ref(false)
/** 生成配置默认只读预览；只有显式点「临时编辑」才允许改文件内容 */
const tempEdit = ref(false)
/** 从数据库生成配置时盖住旧内容，避免被误认为最新结果；首屏默认就是加载态 */
const genLoading = ref(true)
let genSeq = 0

const checking = ref(false)
const saving = ref(false)
const reloading = ref(false)
const starting = ref(false)
const stopping = ref(false)
const scanning = ref(false)
/** 切换查看磁盘文件时也盖一层加载遮罩，避免先看到空白编辑器 */
const orgLoading = ref(false)
/** 最近一次校验通过时的配置签名；配置或路径变化后自动失效 */
const validatedSignature = ref('')

const deployVisible = ref(false)
const deployMode = ref<'save' | 'reload'>('reload')
const deployComment = ref('')
const deployError = ref('')
const deployManual = ref(false)
const deployWarning = computed(() => {
  if (!deployManual.value) return ''
  return deployMode.value === 'save'
    ? '当前包含手动临时修改：只会覆盖线上 nginx.conf 与 conf.d，不会回写反向代理、参数等配置，下次生成会被覆盖。确认上线？'
    : '当前包含手动临时修改：只会覆盖线上 nginx.conf 与 conf.d 并重载，不会回写反向代理、参数等配置，下次生成会被覆盖。确认执行？'
})
const deployActionText = computed(() => (deployMode.value === 'save' ? '确认上线' : '确认'))

const output = ref('')
const outputOk = ref(true)
const outputTitle = ref('')
const outputBox = ref<HTMLElement>()

const gen = reactive<{ main: string; files: ConfFile[] }>({ main: '', files: [] })
const org = reactive<{ main: string; files: ConfFile[] }>({ main: '', files: [] })
const editorLoading = computed(() => (mode.value === 'gen' ? genLoading.value : orgLoading.value))

/** keep-alive 首次挂载时 onActivated 也会触发，跳过这一次避免重复请求 */
let firstActivation = true
/** 页面是否处于激活状态：keep-alive 缓存后窗口 focus 事件仍会触发，需要自己判断 */
let pageActive = true

const fileItems = computed(() => {
  const src = mode.value === 'gen' ? gen : org
  return [{ name: MAIN_NAME }, ...src.files.map((file) => ({ name: file.name }))]
})

const currentFiles = computed(() => (mode.value === 'gen' ? gen.files : org.files))

function lineCount(text: string): string {
  const count = String(text ?? '').split('\n').length
  return count > 1 ? `${count} 行` : ''
}

function markClean() {
  dirty.value = false
}

/* ---------------- 未保存守卫 ---------------- */

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(async () => {
  if (!dirty.value) return true
  const confirmed = await ElMessageBox.confirm(
    '当前配置有未保存的修改，离开后将丢失。确认离开？',
    '未保存的修改',
    { type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '留在本页' }
  )
    .then(() => true)
    .catch(() => false)
  if (confirmed) dirty.value = false
  return confirmed
})

const currentText = computed({
  get: () => {
    const src = mode.value === 'gen' ? gen : org
    if (activeName.value === MAIN_NAME) return src.main
    return src.files.find((file) => file.name === activeName.value)?.conf ?? ''
  },
  set: (value: string) => {
    const src = mode.value === 'gen' ? gen : org
    const target = activeName.value === MAIN_NAME
      ? src.main
      : src.files.find((file) => file.name === activeName.value)?.conf ?? ''
    // 切换文件时编辑器会把新文件的完整内容 emit 回来，值相同不算修改
    if (value === target) return

    dirty.value = true
    if (activeName.value === MAIN_NAME) {
      src.main = value
      return
    }
    const file = src.files.find((item) => item.name === activeName.value)
    if (file) file.conf = value
  }
})

/** 后端返回的是带 <span>/<br> 的 HTML，转成终端风格纯文本 */
function plain(text: string): string {
  return String(text ?? '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .trim()
}

async function showOutput(text: string, ok: boolean, title: string) {
  output.value = plain(text)
  outputOk.value = ok
  outputTitle.value = title
  await nextTick()
  if (outputBox.value) outputBox.value.scrollTop = outputBox.value.scrollHeight
}

async function loadGen(blocking = true) {
  const seq = ++genSeq
  if (blocking) genLoading.value = true
  try {
    const data = await loadConf()
    if (seq !== genSeq) return
    gen.main = data.conf ?? ''
    gen.files = data.fileList ?? []
    await nextTick()
    markClean()
    tempEdit.value = false
    if (!fileItems.value.some((item) => item.name === activeName.value)) {
      activeName.value = MAIN_NAME
    }
  } finally {
    if (seq === genSeq && blocking) genLoading.value = false
  }
}

async function loadOnline() {
  if (!paths.nginxPath) {
    ElMessage.warning('请先填写 nginx.conf 路径')
    return
  }
  orgLoading.value = true
  try {
    const data = await loadOrg(paths.nginxPath)
    org.main = data.conf ?? ''
    org.files = data.fileList ?? []
    orgVersion.value += 1
    await nextTick()
    // 线上文件是只读视图，切换过来不应该清掉「生成配置」里的未保存修改
    if (!org.files.some((file) => file.name === activeName.value) && activeName.value !== MAIN_NAME) {
      activeName.value = MAIN_NAME
    }
  } finally {
    orgLoading.value = false
  }
}

async function regenerateGen() {
  if (tempEdit.value || dirty.value) {
    const confirmed = await ElMessageBox.confirm(
      '重新生成会丢弃当前临时编辑的内容，并按数据库重新生成。继续？',
      '重新生成',
      { type: 'warning', confirmButtonText: '重新生成', cancelButtonText: '取消' }
    ).catch(() => false)
    if (!confirmed) return
  }
  try {
    await loadGen()
    ElMessage.success('已按数据库重新生成')
  } catch (error) {
    ElMessage.error((error as Error).message || '重新生成失败')
  }
}

async function refreshCurrent() {
  if (mode.value === 'gen') {
    await regenerateGen()
  } else {
    await loadOnline()
    ElMessage.success('已重新读取磁盘文件')
  }
}

async function exitTempEdit() {
  if (dirty.value) {
    const confirmed = await ElMessageBox.confirm(
      '退出临时编辑会丢弃未保存的手动修改，并按数据库重新生成配置。继续？',
      '退出临时编辑',
      { type: 'warning', confirmButtonText: '退出并重新生成', cancelButtonText: '继续编辑' }
    ).catch(() => false)
    if (!confirmed) return
  }
  try {
    await loadGen()
    ElMessage.success('已退出临时编辑，恢复为生成配置预览')
  } catch (error) {
    ElMessage.error((error as Error).message || '重新生成失败')
  }
}

/**
 * 回到本页或窗口重新获得焦点时，静默同步其他地方（反向代理、参数模板等）
 * 刚改过的数据。有未保存修改时不动编辑器，避免覆盖用户输入。
 */
async function syncLatest(blocking = false) {
  if (blocking && mode.value === 'gen' && !dirty.value && !tempEdit.value) {
    genLoading.value = true
  }
  try {
    await nginx.refresh()
    if (dirty.value || tempEdit.value) return
    const split = await getKey('decompose').catch(() => null)
    if (split !== null) decompose.value = String(split).toLowerCase() === 'true'
    if (mode.value === 'gen') await loadGen(blocking)
    else if (paths.nginxPath) await loadOnline()
  } catch {
    // 后台同步失败不打扰，用户手动点「重新生成 / 重新读取」时会看到错误
  } finally {
    if (blocking) genLoading.value = false
  }
}

async function onModeChange(value?: string | number | boolean) {
  if (value === 'org') {
    await loadOnline()
  } else if (value === 'gen' && !dirty.value && !tempEdit.value) {
    // 切回生成配置时重新按数据库生成，避免展示切走前的旧内容
    await loadGen().catch((error) => {
      ElMessage.error((error as Error).message || '从数据库生成配置失败')
    })
  }
}

/** 分段切换「生成配置 / 磁盘文件」 */
async function setMode(next: 'gen' | 'org') {
  if (mode.value === next) return
  mode.value = next
  await onModeChange(next)
}

function onModeSelect(value: string) {
  if (value === 'gen' || value === 'org') void setMode(value)
}

async function onDecomposeChange(value: string | number | boolean) {
  try {
    await setDecompose(Boolean(value))
    await loadGen()
    ElMessage.success(value ? '已开启按域名拆分' : '已关闭拆分')
  } catch (error) {
    ElMessage.error((error as Error).message || '切换失败')
  }
}

/* ---------------- 路径 ---------------- */

/** 输入安装目录后自动探测 nginx.exe / nginx.conf */
let scanTimer: ReturnType<typeof setTimeout> | undefined

interface ScanOptions {
  /** 手动点「自动检测」时才提示识别结果 */
  notifySuccess?: boolean
  /** 检测不到文件时是否报错 */
  notifyFailure?: boolean
  /** 只补空字段，不覆盖已填好的路径 */
  onlyMissing?: boolean
}

async function scanDir(options: ScanOptions = {}) {
  const dir = (paths.nginxDir || '').trim()
  if (!dir) {
    missingDirs.value = []
    if (options.notifyFailure) ElMessage.warning('请先填写安装目录')
    return
  }

  clearTimeout(scanTimer)
  scanning.value = true
  try {
    const data = await scanNginxDir(dir)
    missingDirs.value = data.missingDirs ?? []
    const filled: string[] = []

    if (data.nginxExe && (!options.onlyMissing || !paths.nginxExe)) {
      paths.nginxExe = data.nginxExe
      filled.push('可执行文件')
    }
    if (data.nginxPath && (!options.onlyMissing || !paths.nginxPath)) {
      paths.nginxPath = data.nginxPath
      filled.push('nginx.conf')
    }
    if (data.nginxDir && (!options.onlyMissing || !paths.nginxDir)) paths.nginxDir = data.nginxDir

    const detected = Boolean(data.nginxExe || data.nginxPath)
    if (detected) {
      if (options.notifySuccess && filled.length) {
        ElMessage.success('已识别：' + filled.join('、'))
      }
    } else if (options.notifyFailure) {
      ElMessage.error(data.message || '没找到 nginx.exe 或 conf/nginx.conf，请在路径设置里手动填写')
    }
  } catch (error) {
    missingDirs.value = []
    if (options.notifyFailure) ElMessage.error((error as Error).message || '检测失败')
  } finally {
    scanning.value = false
  }
}

/** 正在输入安装目录时静默探测，不弹成功提示 */
function scheduleScan() {
  clearTimeout(scanTimer)
  scanTimer = setTimeout(() => scanDir(), 600)
}

async function savePaths() {
  try {
    const saved = await saveCmd(paths)
    Object.assign(paths, saved ?? paths)
    pathVisible.value = false
    ElMessage.success('路径已保存')
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  }
}

/* ---------------- 操作 ---------------- */

function currentJson(): string {
  return buildConfJson(paths.nginxPath, gen.main, gen.files)
}

/** 校验不仅和配置内容有关，也和 nginx 可执行文件 / 安装目录有关 */
const currentSignature = computed(
  () => `${currentJson()}\n--exe--\n${paths.nginxExe}\n--dir--\n${paths.nginxDir}`
)
const checkValid = computed(
  () => Boolean(validatedSignature.value) && validatedSignature.value === currentSignature.value
)

async function doCheck() {
  const signature = currentSignature.value
  checking.value = true
  validatedSignature.value = ''
  try {
    const result = await checkConf(paths, currentJson())
    const ok = plain(result).includes('successful')
    if (ok && signature === currentSignature.value) {
      validatedSignature.value = signature
    } else if (ok) {
      ElMessage.warning('校验期间配置发生变化，请重新校验')
    }
    await showOutput(result, ok, ok ? '校验通过' : '校验未通过')
    if (!ok) ElMessage.warning('校验未通过，请看下方输出')
  } catch (error) {
    await showOutput((error as Error).message, false, '校验失败')
  } finally {
    checking.value = false
  }
}

function openDeployDialog(mode: 'save' | 'reload') {
  if (!checkValid.value) {
    ElMessage.warning(
      mode === 'save'
        ? '请先校验配置，校验通过后才能上线'
        : '请先校验配置，校验通过后才能上线并重载'
    )
    return
  }
  if (genLoading.value) {
    ElMessage.warning('正在从数据库生成配置，请稍后再上线')
    return
  }
  deployMode.value = mode
  deployManual.value = tempEdit.value || dirty.value
  deployComment.value = ''
  deployError.value = ''
  deployVisible.value = true
}

async function confirmDeploy() {
  const comment = deployComment.value.trim()
  if (!comment) {
    deployError.value = '请填写本次上线注释'
    return
  }
  if (saving.value) return
  deployVisible.value = false
  await runDeploy(deployMode.value, comment)
}

async function runDeploy(mode: 'save' | 'reload', comment: string) {
  const manual = deployManual.value
  // 每次写入线上后都要求重新校验，避免沿用上一次的通过状态
  validatedSignature.value = ''
  saving.value = true
  try {
    await replaceConf(currentJson(), comment)
    markClean()
    if (mode === 'save') {
      ElMessage.success(manual ? '临时修改已上线（仅本次生效）' : '已上线')
      return
    }
    const result = await reloadNginx(paths)
    const ok = !plain(result).includes('失败')
    await showOutput(result, ok, ok ? '已上线并重载' : '重载失败')
    if (!ok) ElMessage.warning('重载失败，请看下方输出')
    await nginx.refresh()
  } catch (error) {
    await showOutput((error as Error).message, false, '执行失败')
  } finally {
    saving.value = false
  }
}

function doSave() {
  openDeployDialog('save')
}

function doSaveAndReload() {
  openDeployDialog('reload')
}

async function reloadOnly() {
  reloading.value = true
  try {
    const result = await reloadNginx(paths)
    const ok = !plain(result).includes('失败')
    await showOutput(result, ok, ok ? '已重载' : '重载失败')
    await nginx.refresh()
  } catch (error) {
    await showOutput((error as Error).message, false, '重载失败')
  } finally {
    reloading.value = false
  }
}

/** 启动 / 停止 nginx */
async function runNginx(cmd: 'startNormal' | 'stopNormal') {
  const isStart = cmd === 'startNormal'
  if (isStart) starting.value = true
  else stopping.value = true

  try {
    const result = await runNginxCmd(cmd)
    const ok = !plain(result).includes('失败')
    // 等进程真正出现/消失，避免顶栏和本页状态慢半拍
    const stateOk = ok ? await nginx.waitFor(isStart) : false
    await showOutput(result, ok, isStart ? '启动 nginx' : '停止 nginx')
    if (ok && stateOk) ElMessage.success(isStart ? '已启动' : '已停止')
    else if (ok) {
      ElMessage.warning(
        isStart
          ? '启动命令已执行，但未检测到 nginx 进程，请查看 logs/error.log'
          : '停止命令已执行，但 nginx 进程仍在运行'
      )
    }
  } catch (error) {
    await showOutput((error as Error).message, false, isStart ? '启动失败' : '停止失败')
  } finally {
    if (isStart) starting.value = false
    else stopping.value = false
  }
}

async function copyText() {
  try {
    await navigator.clipboard.writeText(currentText.value)
    ElMessage.success('已复制当前文件')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

async function copyDirPath() {
  const value = paths.nginxDir
  if (!value) {
    ElMessage.warning('尚未设置 nginx 安装目录')
    return
  }
  try {
    await navigator.clipboard.writeText(value)
    ElMessage.success('已复制安装目录')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

async function onMoreCommand(command: string) {
  if (command === 'paths') {
    if (!auth.isSuper) {
      ElMessage.warning('需要超级管理员权限')
      return
    }
    pathVisible.value = true
    return
  }
  if (command === 'refresh') {
    await refreshCurrent()
    return
  }
  if (command === 'save') {
    await doSave()
    return
  }
  if (command === 'reload') {
    await reloadOnly()
    return
  }
  if (command === 'start') {
    await runNginx('startNormal')
    return
  }
  if (command === 'stop') {
    const confirmed = await ElMessageBox.confirm('停止后所有由本机 nginx 承载的站点都会不可用，确认停止？', '停止 nginx', {
      type: 'warning',
      confirmButtonText: '停止',
      cancelButtonText: '取消'
    }).catch(() => false)
    if (confirmed) await runNginx('stopNormal')
  }
}

function onKeydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    if (mode.value === 'gen' && paths.nginxPath) void doSaveAndReload()
  }
}

/* ---------------- 初始化 ---------------- */

async function onWindowFocus() {
  if (!pageActive || document.visibilityState === 'hidden') return
  await syncLatest()
}

onMounted(async () => {
  // 生成配置不依赖 nginx 路径设置，和路径读取、nginx 状态刷新并行，减少首屏等待
  const genTask = loadGen().catch((error) => {
    ElMessage.error((error as Error).message || '从数据库生成配置失败')
  })
  const refreshTask = Promise.all([
    nginx.refresh().catch(() => undefined),
    nginx.ensureHealth()
  ])

  const [path, exe, dir, split] = await Promise.all([
    getKey('nginxPath').catch(() => ''),
    getKey('nginxExe').catch(() => ''),
    getKey('nginxDir').catch(() => ''),
    getKey('decompose').catch(() => '')
  ])

  // 只补空字段：初始化期间用户可能已经手填了，不能被后端值覆盖
  if (!paths.nginxPath) paths.nginxPath = path ?? ''
  if (!paths.nginxExe) paths.nginxExe = exe ?? ''
  if (!paths.nginxDir) paths.nginxDir = dir ?? ''
  pathsLoaded.value = true
  decompose.value = String(split ?? '').toLowerCase() === 'true'

  await Promise.all([genTask, refreshTask])

  // 进页面时后台静默探测一次；只补空字段，找不到文件才提示（宿主机直连模式与普通模式一致）
  if (paths.nginxDir) {
    await scanDir({ notifyFailure: true, onlyMissing: true })
  }

  window.addEventListener('keydown', onKeydown)
  window.addEventListener('focus', onWindowFocus)
  window.addEventListener('beforeunload', onBeforeUnload)
})

onActivated(() => {
  pageActive = true
  if (firstActivation) {
    firstActivation = false
    return
  }
  void syncLatest(true)
})

onDeactivated(() => {
  pageActive = false
  pathVisible.value = false
})

onBeforeUnmount(() => {
  if (scanTimer) clearTimeout(scanTimer)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('focus', onWindowFocus)
  window.removeEventListener('beforeunload', onBeforeUnload)
})
</script>

<style scoped lang="scss">
.conf-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

/* ---------- 顶部操作条 ---------- */
.page-head {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 12px 16px;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);

  :deep(.el-button.is-disabled) {
    opacity: 0.45;
  }
}

.target-label {
  flex: none;
  font-size: 12px;
  color: var(--app-text-3);
}

.head-sep {
  flex: none;
  width: 1px;
  height: 18px;
  margin: 0 2px;
  background: var(--app-line-strong);
}

.copy-dir {
  flex: none;
  font-size: 12px;
}

.path-chip {
  display: inline-flex;
  flex: none;
  align-items: center;
  max-width: 360px;
  min-width: 0;
  padding: 3px 10px;
  margin: 0;
  overflow: hidden;
  font: inherit;
  cursor: pointer;
  background: var(--app-subtle);
  border: 1px solid var(--app-line);
  border-radius: 6px;

  &:focus-visible {
    outline: 2px solid var(--primary);
    outline-offset: 2px;
  }

  &.static {
    cursor: default;
  }

  .path-text {
    min-width: 0;
    overflow: hidden;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    color: var(--primary);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &:hover:not(.static) {
    border-color: var(--primary);
  }

  &.empty .path-text {
    color: var(--app-text-2);
  }
}

.drawer-inline {
  display: flex;
  gap: 8px;
  width: 100%;
}

.field-hint {
  width: 100%;
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.drawer-warning {
  margin-top: 4px;
}

/* ---------- 工作区 ---------- */
.workspace {
  display: grid;
  flex: 1;
  grid-template-columns: 230px minmax(0, 1fr);
  gap: 12px;
  min-height: 360px;
}

.pane-hd {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  border-bottom: 1px solid var(--app-line);

  .hd-title {
    font-size: 13px;
    font-weight: 600;
  }

  .count {
    padding: 0 6px;
    font-size: 11px;
    color: var(--el-text-color-secondary);
    background: var(--app-bg);
    border-radius: 9px;
  }
}

.file-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.file-list {
  flex: 1;
  padding: 6px;
  overflow-y: auto;
}

.file-group {
  padding: 8px 10px 4px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  letter-spacing: 0.04em;
}

.fi-meta {
  flex: none;
  margin-left: auto;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.file-item {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 7px 10px;
  font: inherit;
  font-size: 12px;
  color: var(--app-text-2);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 7px;
  transition: background 0.15s, color 0.15s;

  &:hover {
    color: var(--app-text);
    background: var(--app-subtle);
  }

  &.active {
    font-weight: 600;
    color: var(--primary);
    background: var(--primary-soft);
  }

  &:focus-visible {
    outline: 2px solid var(--primary);
    outline-offset: -2px;
  }

  .fi-icon {
    flex: none;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }

  .fi-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .fi-tag {
    flex: none;
    margin-left: auto;
    padding: 0 5px;
    font-size: 11px;
    font-weight: 400;
    color: var(--el-text-color-secondary);
    border: 1px solid var(--app-line);
    border-radius: 4px;
  }
}

.editor-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.editor-hd {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 10px 14px;
}

.readonly-tip {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 8px 14px;
  font-size: 12px;
  color: #b45309;
  background: #fffbeb;
  border-top: 1px solid #fef3c7;
  border-bottom: 1px solid #fef3c7;

  .el-icon {
    flex: none;
    font-size: 14px;
  }
}

.file-now {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;

  .fn {
    overflow: hidden;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 13px;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.editor-wrap {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;

  :deep(.code-editor) {
    flex: 1;
    border: 0;
    border-radius: 0;
  }
}

.editor-tip {
  flex: none;
  padding: 8px 14px;
  margin: 0;
  font-size: 12px;
  border-top: 1px solid var(--app-line);
}

/* ---------- 输出 ---------- */
.output {
  flex: none;
  overflow: hidden;

  .ok {
    color: var(--ok);
  }

  .bad {
    color: var(--err);
  }
}

.terminal {
  max-height: 200px;
}

.output-empty {
  padding: 18px;
  font-size: 12px;
  color: #8b98ab;
  text-align: center;
  background: #0f141c;
}

/* 窄屏：文件栏变成顶部横向列表，编辑器占满剩余高度 */
@media (max-width: 900px) {
  .workspace {
    grid-template-columns: 1fr;
    grid-template-rows: auto minmax(320px, 1fr);
    min-height: 0;
  }

  .file-pane {
    max-height: 190px;
  }

  .file-list {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    align-content: flex-start;
    padding: 4px 8px 8px;
  }

  .file-group {
    flex: 1 0 100%;
    padding: 6px 4px 2px;
  }

  .file-item {
    width: auto;
    max-width: 100%;
    padding: 6px 8px;
    background: var(--app-subtle);
  }

  .file-item .fi-meta,
  .file-item .fi-tag {
    display: none;
  }

  .editor-hd {
    gap: 8px;
  }

  .terminal {
    max-height: 160px;
  }
}

@media (max-width: 560px) {
  .page-head {
    gap: 8px;
  }

  .page-head .el-button {
    flex: 1 1 auto;
  }
}

.deploy-warning {
  padding: 10px 12px;
  margin-bottom: 16px;
  font-size: 12px;
  line-height: 1.65;
  color: #667085;
  background: #f9fafb;
  border: 1px solid #eef2f6;
  border-radius: 6px;
}

.deploy-form {
  :deep(.el-form-item) {
    margin-bottom: 0;
  }

  :deep(.el-form-item__label) {
    padding-bottom: 6px;
    font-size: 12px;
    color: #667085;
  }
}

.deploy-hint {
  margin-top: 10px;
  font-size: 11px;
  line-height: 1.6;
  color: #98a2b3;
}

:global(.deploy-dialog) {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

:global(.deploy-dialog .el-dialog__header) {
  padding: 20px 22px;
  margin: 0;
  border-bottom: 1px solid #eef2f6;
}

:global(.deploy-dialog .el-dialog__title) {
  font-size: 17px;
  font-weight: 600;
  color: #111827;
}

:global(.deploy-dialog .el-dialog__footer) {
  padding: 14px 22px;
  border-top: 1px solid #eef2f6;
}
</style>
