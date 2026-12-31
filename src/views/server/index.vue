<template>
  <div class="page">
    <ProTable
    ref="tableRef"
    title="反向代理"
    :columns="columns"
    :search-fields="searchFields"
    :load="loadRows"
    selectable
    row-clickable
    empty-text="暂无反向代理配置"
    @selection-change="onSelectionChange"
    @row-click="openEdit"
  >
    <template #toolbar>
      <el-button size="small" :loading="checkingPorts" @click="checkPorts">端口检测</el-button>
      <el-button size="small" @click="openImport">从配置导入</el-button>
      <el-button
        size="small"
        :disabled="selection.length === 0"
        title="为选中的反向代理统一设置证书引用"
        @click="batchCertVisible = true"
      >
        批量设置证书
      </el-button>
      <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">
        删除所选
      </el-button>
      <el-button size="small" type="primary" @click="openCreate">新增代理</el-button>
    </template>

    <template #domain="{ row }">
      <div class="domain-cell">
        <div class="domain-main">
          <span class="domain-name" :title="row.serverName || '（未命名）'">{{ row.serverName || '（未命名）' }}</span>
          <button
            v-if="row.serverName"
            class="copy-domain"
            type="button"
            :title="`复制域名 ${row.serverName}`"
            :aria-label="`复制域名 ${row.serverName}`"
            @click.stop="copyDomain(row.serverName)"
          >
            <el-icon><DocumentCopy /></el-icon>
          </button>
        </div>
        <span v-if="row.descr" class="domain-descr" :title="row.descr">{{ row.descr }}</span>
      </div>
    </template>

    <template #target="{ row }">
      <ProxyPathList :items="row.targetItems ?? []" />
    </template>

    <template #ports="{ row }">
      <span v-if="listenItems(row).length" class="port-chips">
        <span
          v-for="item in listenItems(row)"
          :key="item.port"
          class="port-chip"
          :class="{ 'is-https': item.protocol === 'HTTPS' }"
          :title="`${item.port} / ${item.protocol}${item.jump ? ' · 跳转到 HTTPS' : ''}`"
        >
          <span class="port-number">{{ item.port }}</span>
          <span class="port-sep">/</span>
          <span class="port-protocol">{{ item.protocol }}</span>
          <el-icon
            v-if="item.jump"
            class="port-jump-icon"
            title="跳转到 HTTPS"
            aria-label="跳转到 HTTPS"
          >
            <TopRight />
          </el-icon>
        </span>
      </span>
      <span v-else class="muted">—</span>
    </template>

    <template #enable="{ row }">
      <el-switch
        :model-value="isEnabled(row.enable)"
        :aria-label="`${row.serverName || '反向代理'} 启用状态`"
        size="small"
        @change="(v: string | number | boolean) => toggleEnable(row, Boolean(v))"
      />
    </template>

    <template #updated="{ row }">
      <span class="muted">{{ formatTime(row.updateTime) }}</span>
    </template>

    <template #actions="{ row }">
      <div class="row-actions">
                  <button class="row-action" type="button" title="编辑" aria-label="编辑" @click.stop="openEdit(row)">
            <el-icon><Edit /></el-icon>
          </button>
                  <button class="row-action" type="button" title="克隆" aria-label="克隆" @click.stop="openClone(row)">
            <el-icon><CopyDocument /></el-icon>
          </button>
                  <button class="row-action danger" type="button" title="删除" aria-label="删除" @click.stop="removeOne(row)">
            <el-icon><Delete /></el-icon>
          </button>
      </div>
    </template>

    <template #empty-action>
      <el-button size="small" type="primary" @click="openCreate">新增反向代理</el-button>
    </template>
  </ProTable>

  <!-- 端口检测结果 -->
  <el-dialog v-model="portVisible" title="端口检测" width="min(560px, 94vw)">
    <div v-if="portOk" class="port-result ok">
      <el-icon><CircleCheckFilled /></el-icon>
      <div>
        <div class="port-title">未发现端口占用</div>
        <div class="muted">
          已检查 {{ portChecked.length }} 个监听端口；nginx 自身占用的 {{ portIgnored }} 个端口已自动忽略。
        </div>
      </div>
    </div>

    <div v-else class="port-result bad">
      <el-icon><WarningFilled /></el-icon>
      <div class="port-body">
        <div class="port-title">以下端口已被占用</div>
        <div class="port-tags">
          <MetaChip
            v-for="item in portConflicts"
            :key="`${item.address}-${item.pid ?? 'unknown'}`"
            class="port-tag"
          >
            <span class="port-tag-addr">{{ item.address }}</span>
            <span v-if="item.process" class="port-tag-proc">
              · {{ item.process }}<template v-if="item.pid"> ({{ item.pid }})</template>
            </span>
          </MetaChip>
        </div>
        <div class="muted port-tip">
          已检查 {{ portChecked.length }} 个监听端口；nginx 自身监听已忽略（{{ portIgnored }} 个）。
          其余占用说明被其他程序占用，启动或重载 nginx 前请先释放。
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="portVisible = false">关闭</el-button>
    </template>
  </el-dialog>

  <!-- 从配置导入 -->
  <el-dialog v-model="importVisible" title="从配置导入" width="min(540px, 94vw)" :close-on-click-modal="false">
    <el-upload
      v-model:file-list="importFileList"
      class="import-upload"
      drag
      multiple
      :auto-upload="false"
      :show-file-list="false"
    >
      <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
      <div class="el-upload__text">拖拽文件到此处，或 <em>点击选择</em></div>
    </el-upload>

    <div v-if="importFileList.length" class="import-files">
      <MetaChip
        v-for="file in importFileList.slice(0, 5)"
        :key="file.uid ?? file.name"
        closable
        class="import-file-tag"
        @close="removeImportFile(file.uid)"
      >
        {{ file.name }}
      </MetaChip>
      <MetaChip v-if="importFileList.length > 5" muted>
        还有 {{ importFileList.length - 5 }} 个文件
      </MetaChip>
    </div>

    <div class="import-note muted">相同监听端口和域名的配置会自动跳过。</div>

    <template #footer>
      <el-button @click="importVisible = false">取消</el-button>
      <el-button type="primary" :loading="importing" @click="doImport">开始导入</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="importResultVisible" title="导入结果" width="min(620px, 94vw)">
    <div class="import-result">
      <div class="result-summary">
        成功导入 <b>{{ importResult.count }}</b> 个，跳过 <b>{{ importResult.skipped }}</b> 个重复配置。
      </div>
      <div v-if="importSkipped.length" class="skipped-list">
        <div v-for="(item, index) in importSkipped" :key="`${item.name}-${item.listen}-${index}`" class="skip-row">
          <span class="skip-name" :title="item.name">{{ item.name }}</span>
          <MetaChip>监听 {{ item.listen || '—' }}</MetaChip>
          <span class="skip-reason">{{ item.reason }}</span>
        </div>
      </div>
    </div>
    <template #footer>
      <el-button type="primary" @click="importResultVisible = false">知道了</el-button>
    </template>
  </el-dialog>

  <ConfigImportDialog
    v-model="serverParamImportVisible"
    title="导入参数"
    context="template"
    :existing-names="serverParamExisting"
    :existing-rows="serverParams"
    @import="importServerParams"
  />

  <ConfigImportDialog
    v-model="locationParamImportVisible"
    title="导入参数"
    context="template"
    :existing-names="locationParamExisting"
    :existing-rows="locations[locationParamImportIndex]?.params ?? []"
    @import="importLocationParams"
  />

  <BatchCertDialog
    v-model="batchCertVisible"
    :rows="selection"
    @applied="onBatchCertApplied"
  />

  <!-- 新增 / 编辑 -->
  <el-dialog
    v-model="visible"
    :title="cloneMode ? '克隆反向代理' : (editingId ? '编辑反向代理' : '新增反向代理')"
    width="min(1200px, 96vw)"
    top="4vh"
    class="server-dialog"
    :close-on-click-modal="false"
    :before-close="beforeDialogClose"
  >
    <ViewModeTabs v-model="viewMode" :tabs="VIEW_MODE_TABS" aria-label="界面布局" />

    <div
      v-loading="loadingDetail"
      element-loading-text="正在加载配置详情…"
      class="edit-layout"
      :class="`view-${viewMode}`"
    >
      <div class="edit-main">
        <el-form label-position="top" :model="form" class="edit-form">
          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">基础信息</span>
            </div>
            <div class="sec-body">
              <el-form-item label="域名" :error="errors.serverName">
                <TagInput
                  v-model="domainList"
                  data-field="serverName"
                  aria-label="域名"
                  placeholder="输入域名后按回车添加"
                  add-placeholder="+ 添加域名"
                  :normalize="normalizeDomain"
                  :validate="validateDomain"
                  :invalid="Boolean(errors.serverName)"
                  @update:model-value="clearError('serverName')"
                />
              </el-form-item>

              <el-form-item label="监听绑定" :error="listenError" data-field="listen">
                <ListenBindingsEditor v-model="bindings" :show-ssl="true" />
                <div class="http-options">
                  <div class="http-option" :class="{ 'is-disabled': plainBindings.length === 0 }">
                    <el-switch
                      v-model="httpShareOn"
                      size="small"
                      :disabled="plainBindings.length === 0"
                      title="请先添加 HTTP 监听"
                    />
                    <span class="http-option-label">共用 server</span>
                    <HintTip title="共用 server" :width="320">
                      HTTP 绑定和 HTTPS 写在同一个 server 里，HTTP 请求会命中同一套 location、认证和访问控制。
                    </HintTip>
                  </div>

                  <div class="http-option" :class="{ 'is-disabled': plainBindings.length === 0 }">
                    <el-switch
                      v-model="rewriteOn"
                      size="small"
                      :disabled="plainBindings.length === 0"
                      title="请先添加 HTTP 监听"
                    />
                    <span class="http-option-label">强制跳转 HTTPS</span>
                    <HintTip title="强制跳转 HTTPS" :width="320">
                      HTTP 请求 301 跳转到 HTTPS（:{{ primaryPort }}）。未开启「共用 server」时会单独生成一个只负责跳转的 server。
                    </HintTip>
                  </div>
                </div>
              </el-form-item>

              <el-form-item label="备注">
                <el-input v-model="form.descr" placeholder="例如：生产主站" />
              </el-form-item>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">HTTPS / SSL</span>
              <div class="sec-switch">
                <el-switch v-model="sslOn" class="ssl-switch" />
              </div>
            </div>
            <div v-if="sslOn" class="sec-body">
              <el-form-item label="SSL 协议版本" :error="errors.protocols">
                <el-checkbox-group v-model="protocolVersions" class="protocol-group" data-field="protocols">
                  <el-checkbox v-for="version in PROTOCOL_OPTIONS" :key="version" :value="version">
                    {{ version }}
                  </el-checkbox>
                </el-checkbox-group>
              </el-form-item>

              <el-form-item :error="errors.pem" class="cert-form-item">
                <template #label>
                  <span class="cert-label-row">
                    <span>证书</span>
                    <span
                      v-if="selectedCert"
                      class="cert-pill"
                      :class="selectedCertUsable ? `is-${certExpireTone}` : 'is-invalid'"
                      :role="selectedCertUsable ? undefined : 'alert'"
                      :title="
                        selectedCertUsable
                          ? `证书到期：${formatDate(selectedCert.endTime)}`
                          : selectedCert.fileError || '证书文件不可用'
                      "
                    >
                      <template v-if="!selectedCertUsable">
                        {{
                          selectedCert.fileState === 'missing'
                            ? '证书文件缺失，请重新选择'
                            : '证书文件无效，请重新选择'
                        }}
                      </template>
                      <template v-else-if="certDaysLeft !== null">
                        有效期至 {{ formatDate(selectedCert.endTime) }} · {{ certExpireText }}
                      </template>
                      <template v-else>证书到期时间未知</template>
                    </span>
                  </span>
                </template>
                <div class="cert-picker-row">
                  <el-select
                    v-model="certId"
                    class="cert-select"
                    data-field="cert"
                    filterable
                    clearable
                    placeholder="选择已有证书"
                  >
                    <el-option
                      v-for="cert in certOptions"
                      :key="cert.id"
                      :label="certLabel(cert)"
                      :value="String(cert.id)"
                      :disabled="!certUsable(cert)"
                    />
                  </el-select>
                </div>
              </el-form-item>

              <div v-if="form.pem || form.key" class="cert-paths">
                <div class="cert-path" :title="form.pem || ''">
                  <span class="cert-path-label">pem</span>
                  <span class="cert-path-value">{{ form.pem || '—' }}</span>
                </div>
                <div class="cert-path" :title="form.key || ''">
                  <span class="cert-path-label">key</span>
                  <span class="cert-path-value">{{ form.key || '—' }}</span>
                </div>
              </div>

              <el-form-item label="HTTP/2">
                <el-select v-model="form.http2" style="width: 100%">
                  <el-option label="关闭" :value="0" />
                  <el-option label="旧版写法 (nginx < 1.25)" :value="1" />
                  <el-option label="新版写法 (nginx ≥ 1.25)" :value="2" />
                </el-select>
              </el-form-item>

              <el-form-item label="加密套件">
                <el-input
                  v-model="form.sslCiphers"
                  type="textarea"
                  :rows="3"
                  placeholder="留空使用默认套件"
                  class="cipher-input"
                />
              </el-form-item>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">IP 访问控制</span>
              <div class="sec-switch">
                <el-switch v-model="accessEnabled" aria-label="启用 IP 访问控制" />
              </div>
            </div>
            <div v-if="accessEnabled" class="sec-body">
                <el-form-item label="访问模式">
                  <el-select v-model="form.denyAllow" style="width: 100%" @change="normalizeServerAccess">
                    <el-option label="黑名单（拒绝名单内 IP）" :value="1" />
                    <el-option label="白名单（只允许名单内 IP）" :value="2" />
                    <el-option label="黑白名单（先允许白名单，再拒绝黑名单）" :value="3" />
                  </el-select>
                </el-form-item>
                <el-form-item v-if="showDenyList" label="黑名单" :error="errors.denyId">
                  <el-select
                    v-model="form.denyId"
                    data-field="denyId"
                    clearable
                    filterable
                    placeholder="选择黑名单"
                    style="width: 100%"
                    @change="clearError('denyId')"
                  >
                    <el-option
                      v-for="row in denyLists"
                      :key="String(row.id)"
                      :label="String(row.name ?? '')"
                      :value="String(row.id)"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item v-if="showAllowList" label="白名单" :error="errors.allowId">
                  <el-select
                    v-model="form.allowId"
                    data-field="allowId"
                    clearable
                    filterable
                    placeholder="选择白名单"
                    style="width: 100%"
                    @change="clearError('allowId')"
                  >
                    <el-option
                      v-for="row in denyLists"
                      :key="String(row.id)"
                      :label="String(row.name ?? '')"
                      :value="String(row.id)"
                    />
                  </el-select>
                </el-form-item>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">用户认证</span>
              <div class="sec-switch">
                <el-switch v-model="authEnabled" class="auth-switch" />
              </div>
            </div>
            <div v-if="authEnabled" class="sec-body">
              <el-form-item label="用户账号" :error="errors.passwordId">
                <el-select
                  v-model="form.passwordId"
                  data-field="passwordId"
                  filterable
                  placeholder="选择用户名单里的账号"
                  style="width: 100%"
                  @change="clearError('passwordId')"
                >
                  <el-option
                    v-for="row in passwordLists"
                    :key="String(row.id)"
                    :label="String(row.name ?? '')"
                    :value="String(row.id)"
                  />
                </el-select>
              </el-form-item>
              <div v-if="passwordLists.length === 0" class="muted access-note">
                还没有用户账号，先到「访问控制 › 用户名单」添加。
              </div>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">Server 级参数</span>
              <span class="sec-count">{{ serverParams.length }}</span>
            </div>
            <div class="sec-body params-body">
              <ParamTable
                v-model="serverParams"
                plain
                show-position
                :templates="serverTemplates"
                :conflicts="serverConflicts"
              >
                <template #footer-actions>
                  <el-button size="small" type="primary" plain @click="openServerParamImport">
                    导入配置
                  </el-button>
                </template>
              </ParamTable>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">代理路径 / URI 模式</span>
              <span class="sec-count">{{ locations.length }}</span>
            </div>
            <div class="sec-body">
              <div class="target-list">
                <div v-for="(loc, index) in locations" :key="index" class="target-card">
                  <span class="target-index">{{ String(index + 1).padStart(2, '0') }}</span>

                  <div class="target-card-inner">
                    <div class="target-head">
                      <div
                        class="location-field"
                        :data-error-key="errors[locKey(index, 'path')] ? locKey(index, 'path') : undefined"
                      >
                        <div class="location-box">
                          <span class="location-prefix">location</span>
                          <el-input
                            v-model="loc.path"
                            placeholder="/"
                            class="target-path"
                            @input="clearError(locKey(index, 'path'))"
                          />
                        </div>
                        <div v-if="errors[locKey(index, 'path')]" class="field-error">
                          {{ errors[locKey(index, 'path')] }}
                        </div>
                      </div>

                      <el-select v-model="loc.type" class="target-type">
                        <el-option label="动态代理" :value="0" />
                        <el-option label="静态代理" :value="1" />
                        <el-option label="负载均衡" :value="2" />
                        <el-option label="空白" :value="3" />
                        <el-option label="重定向" :value="4" />
                      </el-select>

                      <button
                        type="button"
                        class="target-remove"
                        title="删除 location"
                        aria-label="删除 location"
                        @click="locations.splice(index, 1)"
                      >
                        <el-icon><Delete /></el-icon>
                      </button>
                    </div>

                    <div v-if="loc.type !== 3" class="target-body">
                      <div
                        v-if="loc.type === 0"
                        class="target-field"
                        :data-error-key="errors[locKey(index, 'value')] ? locKey(index, 'value') : undefined"
                      >
                        <span class="field-label">转发地址</span>
                        <el-input
                          v-model="loc.value"
                          placeholder="http://10.0.0.11:8080/"
                          @input="clearError(locKey(index, 'value'))"
                        />
                        <div v-if="errors[locKey(index, 'value')]" class="field-error">
                          {{ errors[locKey(index, 'value')] }}
                        </div>
                      </div>

                      <div v-else-if="loc.type === 1" class="target-grid">
                        <div
                          class="target-field field-wide"
                          :data-error-key="errors[locKey(index, 'rootPath')] ? locKey(index, 'rootPath') : undefined"
                        >
                          <span class="field-label">站点目录</span>
                          <el-select
                            v-model="loc.rootPath"
                            filterable
                            allow-create
                            clearable
                            placeholder="选择静态站点，或手填目录"
                            @change="clearError(locKey(index, 'rootPath'))"
                          >
                            <el-option
                              v-for="site in wwwSites"
                              :key="site.id || site.dir"
                              :label="site.descr ? `${site.descr} · ${site.dir}` : site.dir"
                              :value="site.dir"
                            />
                          </el-select>
                          <div v-if="errors[locKey(index, 'rootPath')]" class="field-error">
                            {{ errors[locKey(index, 'rootPath')] }}
                          </div>
                        </div>
                        <div class="target-field">
                          <span class="field-label">首页</span>
                          <el-input v-model="loc.rootPage" placeholder="index.html" />
                        </div>
                        <div class="target-field">
                          <span class="field-label">根类型</span>
                          <el-select v-model="loc.rootType">
                            <el-option label="root" value="root" />
                            <el-option label="alias" value="alias" />
                          </el-select>
                        </div>
                      </div>

                      <div v-else-if="loc.type === 2" class="target-grid">
                        <div
                          class="target-field field-wide"
                          :data-error-key="errors[locKey(index, 'upstreamId')] ? locKey(index, 'upstreamId') : undefined"
                        >
                          <span class="field-label">负载均衡</span>
                          <el-select
                            v-model="loc.upstreamId"
                            placeholder="选择负载均衡"
                            @change="clearError(locKey(index, 'upstreamId'))"
                          >
                            <el-option
                              v-for="up in upstreams"
                              :key="up.id"
                              :label="up.descr || up.name"
                              :value="String(up.id)"
                            />
                          </el-select>
                          <div v-if="errors[locKey(index, 'upstreamId')]" class="field-error">
                            {{ errors[locKey(index, 'upstreamId')] }}
                          </div>
                        </div>
                        <div class="target-field field-wide">
                          <span class="field-label">额外路径</span>
                          <el-input v-model="loc.upstreamPath" placeholder="可空" />
                        </div>
                      </div>

                      <div
                        v-else-if="loc.type === 4"
                        class="target-field"
                        :data-error-key="errors[locKey(index, 'returnUrl')] ? locKey(index, 'returnUrl') : undefined"
                      >
                        <span class="field-label">重定向地址</span>
                        <el-input
                          v-model="loc.returnUrl"
                          placeholder="https://other.com"
                          @input="clearError(locKey(index, 'returnUrl'))"
                        />
                        <div v-if="errors[locKey(index, 'returnUrl')]" class="field-error">
                          {{ errors[locKey(index, 'returnUrl')] }}
                        </div>
                      </div>
                    </div>

                    <div class="target-params-panel" :class="{ 'is-open': loc.paramsOpen }">
                      <button
                        type="button"
                        class="params-toggle"
                        :aria-expanded="Boolean(loc.paramsOpen)"
                        @click="toggleLocParams(loc)"
                      >
                        <span>{{ loc.paramsOpen ? '收起参数' : '展开参数' }}</span>
                        <span class="param-count">{{ loc.params?.length ?? 0 }}</span>
                        <span class="grow" />
                        <el-icon class="param-arrow" :class="{ open: loc.paramsOpen }"><ArrowDown /></el-icon>
                      </button>

                      <div v-if="loc.paramsOpen" class="target-params">
                        <ParamTable
                          v-model="loc.params"
                          plain
                          show-position
                          :templates="locationTemplates"
                          :conflicts="buildLocationParamConflicts(loc)"
                        >
                          <template #footer-actions>
                            <el-button
                              size="small"
                              type="primary"
                              plain

                              @click="openLocationParamImport(index)"
                            >
                              导入配置
                            </el-button>
                          </template>
                        </ParamTable>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div class="add-rule-foot">
                <el-button class="add-rule-end" @click="addLocation">添加 location</el-button>
              </div>
            </div>
          </section>
        </el-form>
      </div>

      <ProxyPreviewPanel
        :preview="preview"
        :loading="previewLoading"
        :error="previewError"
        include-hint="（如 IP 名单）"
        @refresh="loadPreview"
        @copy="copyPreview"
      />
    </div>

    <template #footer>
      <el-button @click="requestClose">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
    </template>
  </el-dialog>

  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onDeactivated, reactive, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox, type UploadRawFile, type UploadUserFile } from 'element-plus'
import { ArrowDown, CircleCheckFilled, CopyDocument, Delete, Document, DocumentCopy, Edit, Plus, Setting, TopRight, UploadFilled, WarningFilled } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import HintTip from '@/components/HintTip.vue'
import ParamTable, { type ParamRow } from '@/components/ParamTable.vue'
import TagInput from '@/components/TagInput.vue'
import ListenBindingsEditor from '@/components/ListenBindingsEditor.vue'
import ConfigImportDialog from '@/components/ConfigImportDialog.vue'
import BatchCertDialog from '@/components/BatchCertDialog.vue'
import ProxyPathList from '@/components/ProxyPathList.vue'
import ViewModeTabs from '@/components/ViewModeTabs.vue'
import ProxyPreviewPanel from '@/components/ProxyPreviewPanel.vue'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { mergeParsedParams } from '@/composables/useParamImport'
import { useProxyPreview } from '@/composables/useProxyPreview'
import { useProxyMetaStore } from '@/stores/proxyMeta'
import { copyText } from '@/utils/clipboard'
import {
  bindingsFromLegacy,
  checkHttpBindings,
  parseListenBindings,
  serializeListenBindings,
  summarizeBindings,
  type ListenBinding
} from '@/utils/listen'
import { formatDate, formatTime } from '@/utils/format'
import {
  isEnabledValue as isEnabled,
  joinListen,
  normalizePort,
  parseListenPorts as listenPorts,
  splitListen,
  validatePort
} from '@/utils/proxy'
import type { ParsedParamRow } from '@/api/conf'
import {
  deleteServer,
  fetchServerDetail,
  fetchServerPage,
  importServerFiles,
  previewServer,
  saveServer,
  testServerPorts,
  setServerEnable,
  type BatchCertResult,
  type ImportSkipped,
  type LocationModel,
  type PortConflict,
  type ServerModel,
  type ServerPreview
} from '@/api/server'
import { fetchUpstreamPage, type UpstreamRow } from '@/api/upstream'
import { fetchTemplateDefaults, fetchTemplateDetail, listTemplates, type TemplateDefault, type TemplateRow } from '@/api/template'
import { fetchCertPage, type CertRow } from '@/api/cert'
import { wwwApi, denyAllowApi, passwordApi } from '@/api/crud'
import { buildLocationParamConflicts, buildServerParamConflicts } from './paramConflicts'

const tableRef = ref<InstanceType<typeof ProTable>>()
const selection = ref<Row[]>([])

const visible = ref(false)
const editingId = ref<string>()
/** 克隆模式：表单里没有 id，保存时走新增；标题显示"克隆反向代理" */
const cloneMode = ref(false)
/** 弹窗布局：只有配置 / 配置+预览 / 只有预览，默认只有配置 */
const viewMode = ref<'config' | 'both' | 'preview'>('config')
const loadingDetail = ref(false)
const saving = ref(false)
const checkingPorts = ref(false)
const portVisible = ref(false)
const portOk = ref(true)
const portConflicts = ref<PortConflict[]>([])
const portChecked = ref<string[]>([])
const portIgnored = ref(0)
const importVisible = ref(false)
const importing = ref(false)
const importFileList = ref<UploadUserFile[]>([])
const importResultVisible = ref(false)
const importResult = reactive({ count: 0, skipped: 0 })
const importSkipped = ref<ImportSkipped[]>([])
const batchCertVisible = ref(false)
const meta = useProxyMetaStore()
const {
  templates,
  certs,
  denyLists,
  passwordLists,
  wwwSites,
  serverDefaults,
  locationDefaults
} = storeToRefs(meta)
const upstreams = storeToRefs(meta).httpUpstreams
const serverParamImportVisible = ref(false)
const serverParamExisting = ref<string[]>([])
const locationParamImportVisible = ref(false)
const locationParamImportIndex = ref(-1)
const locationParamExisting = ref<string[]>([])
const serverParams = ref<ParamRow[]>([])
const locations = ref<LocationDraft[]>([])
const formDirty = ref(false)
/** 打开弹窗/回填详情期间不把程序性赋值算成"用户修改" */
const dirtyReady = ref(false)

const DEFAULT_SSL_CIPHERS =
  'ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:' +
  'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:' +
  'ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:' +
  'DHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384:' +
  '!aNULL:!eNULL:!DH:!EXPORT:!DES:!RC4:!MD5:!PSK:!RC'

/** 勾选顺序固定，保证生成的 ssl_protocols 稳定 */
const PROTOCOL_OPTIONS = ['TLSv1', 'TLSv1.1', 'TLSv1.2', 'TLSv1.3']
const VIEW_MODE_TABS = [
  { label: '配置视图', value: 'config' },
  { label: '分屏视图', value: 'both' },
  { label: '预览视图', value: 'preview' }
]

const form = reactive<ServerModel>({
  listen: '80',
  listenJson: '',
  serverName: '',
  descr: '',
  ssl: 0,
  http2: 0,
  rewrite: 0,
  rewriteListen: '',
  httpShare: 0,
  enable: true,
  protocols: 'TLSv1.2 TLSv1.3',
  sslCiphers: DEFAULT_SSL_CIPHERS,
  denyAllow: 0,
  denyId: '',
  allowId: ''
})

type LocationDraft = LocationModel & {
  params: ParamRow[]
  paramsOpen?: boolean
}


const sslOn = computed({
  get: () => form.ssl === 1,
  set: (value: boolean) => {
    if (!value) {
      form.rewrite = 0
      form.httpShare = 0
      bindings.value = bindings.value.map((item) => ({ ...item, ssl: 0 }))
      return
    }
    const list = bindings.value.map((item) => ({ ...item }))
    if (!list.some((item) => item.ssl)) {
      if (list.length === 0) {
        list.push({ ip: '', port: '443', ssl: 1 })
      } else {
        if (list.length === 1 && list[0].port === '80') list[0].port = '443'
        list[0].ssl = 1
      }
      bindings.value = list
    } else {
      form.ssl = 1
    }
    // 开启 SSL 时尽量自动匹配证书，避免只生成 listen ssl 却没有 ssl_certificate
    if (!form.pem || !form.key) {
      const cert = matchCert()
      if (cert) {
        form.pem = cert.pem
        form.key = cert.key
      }
    }
  }
})

/** SSL 协议版本勾选；写回 form.protocols 时保持固定顺序 */
const protocolVersions = computed<string[]>({
  get: () =>
    PROTOCOL_OPTIONS.filter((version) => String(form.protocols || '').split(/\s+/).includes(version)),
  set: (values: string[]) => {
    form.protocols = PROTOCOL_OPTIONS.filter((version) => values.includes(version)).join(' ')
    clearError('protocols')
  }
})

const accessEnabled = ref(false)
watch(accessEnabled, (value) => {
  if (!value) {
    form.denyAllow = 0
    form.denyId = ''
    form.allowId = ''
    clearError('denyId')
    clearError('allowId')
  } else if (![1, 2, 3].includes(Number(form.denyAllow ?? 0))) {
    form.denyAllow = 1
  }
})

const showDenyList = computed(
  () => accessEnabled.value && [1, 3].includes(Number(form.denyAllow ?? 0))
)
const showAllowList = computed(
  () => accessEnabled.value && [2, 3].includes(Number(form.denyAllow ?? 0))
)

function normalizeServerAccess() {
  if (!showDenyList.value) form.denyId = ''
  if (!showAllowList.value) form.allowId = ''
}

/** 用户认证（basic auth）：开关只控制是否引用用户名单，账号 id 存在 passwordId 里 */
const authEnabled = ref(false)
watch(authEnabled, (value) => {
  if (!value) form.passwordId = ''
})

function matchCert(): CertRow | undefined {
  const names = String(form.serverName || '')
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter(Boolean)
  const matched = usableCerts.value.find((cert) => {
    const domains = String(cert.domain || '')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    return domains.some((domain) => names.includes(domain))
  })
  return matched ?? (usableCerts.value.length === 1 ? usableCerts.value[0] : undefined)
}

const rewriteOn = computed({
  get: () => form.rewrite === 1,
  set: (value: boolean) => {
    form.rewrite = value ? 1 : 0
  }
})

const httpShareOn = computed({
  get: () => form.httpShare === 1,
  set: (value: boolean) => {
    form.httpShare = value ? 1 : 0
  }
})

/** Server 级参数与上方开关/输入框自动生成指令的冲突提示 */
const serverConflicts = computed(() => buildServerParamConflicts(form))

/** 监听绑定：结构化 listenJson 为唯一数据源，旧列仅作摘要兼容 */
const bindings = computed<ListenBinding[]>({
  get: () => {
    const parsed = parseListenBindings(form.listenJson)
    if (parsed.length) return parsed
    return bindingsFromLegacy({
      listen: form.listen ?? '',
      ssl: Number(form.ssl) || 0,
      rewriteListen: form.rewriteListen ?? '',
      httpShare: Number(form.httpShare) || 0
    })
  },
  set: (list) => {
    const normalized = list.map((item) => ({
      ip: item.ip.trim(),
      port: item.port.trim(),
      ssl: item.ssl ? 1 : 0
    }))
    form.listenJson = serializeListenBindings(normalized)
    const summary = summarizeBindings(normalized)
    form.listen = summary.listen
    form.ssl = summary.ssl
    form.rewriteListen = summary.rewriteListen
    if (!summary.rewriteListen) {
      form.rewrite = 0
      form.httpShare = 0
    } else if (!form.rewrite && !form.httpShare) {
      form.httpShare = 1
    }
    clearError('listen')
    clearError('listenIp')
    clearError('rewriteListen')
    clearError('rewriteIp')
  }
})

/** HTTP（非 SSL）绑定：用于控制共用 server / 强制跳转开关 */
const plainBindings = computed(() => bindings.value.filter((item) => !item.ssl))

// 没有 HTTP 绑定时关闭共用/强制跳转；有 HTTP 绑定但未选用途时默认共用 server
watch(
  () => plainBindings.value.length,
  (count) => {
    if (!count) {
      form.rewrite = 0
      form.httpShare = 0
    } else if (!form.rewrite && !form.httpShare) {
      form.httpShare = 1
    }
  }
)

/** 域名列表：form.serverName 用空格分隔存储，界面用标签展示 */
const domainList = computed<string[]>({
  get: () =>
    String(form.serverName ?? '')
      .split(/[\s,]+/)
      .map((name) => name.trim())
      .filter(Boolean),
  set: (names: string[]) => {
    form.serverName = names.join(' ')
  }
})

/** 域名统一小写、去掉结尾的点；~ 开头的正则 server_name 保持原样 */
function normalizeDomain(value: string): string {
  const text = value.trim()
  if (text.startsWith('~')) return text
  return text.toLowerCase().replace(/\.+$/, '')
}

function validateDomain(value: string): string {
  if (/^[a-z][a-z0-9+.-]*:\/\//.test(value)) return '域名不需要带 http:// 或 https:// 前缀'
  if (/:\d+$/.test(value)) return '域名不需要带端口，端口填在下面的监听端口里'
  if (/[/?#]/.test(value)) return `域名「${value}」不能包含 / ? #`
  if (/[;{}]/.test(value)) return `域名「${value}」不能包含 ; { }`
  if (value.length > 253) return '域名长度不能超过 253 个字符'
  return ''
}

/** 取监听地址里的第一个端口 */
function listenPort(value: unknown): string {
  return splitListen(value).ports.split(',')[0]?.trim() ?? ''
}

/** 主监听端口，用于展示 HTTP -> HTTPS 的跳转方向 */
const primaryPort = computed(() => listenPort(form.listen) || '443')

/** 证书记录是否可用于代理引用：文件缺失或无效时不可选 */
function certUsable(cert: CertRow | undefined): boolean {
  if (!cert?.id || !cert.pem || !cert.key) return false
  return cert.fileState !== 'missing' && cert.fileState !== 'invalid'
}

/** 当前选中的证书（按 pem/key 匹配，含已失效记录，便于提示问题） */
const selectedCert = computed(() =>
  certs.value.find((cert) => cert.id && cert.pem && cert.key && cert.pem === form.pem && cert.key === form.key)
)

const selectedCertUsable = computed(() => certUsable(selectedCert.value))

/** 证书管理里已经签好/上传好且文件可用的证书记录 */
const usableCerts = computed(() => certs.value.filter((cert) => certUsable(cert)))

/** 当前引用若已失效仍保留在选项中并禁用，便于看清是哪条证书记录出了问题 */
const certOptions = computed(() => {
  const list = usableCerts.value.slice()
  const current = selectedCert.value
  if (current && !list.some((item) => String(item.id) === String(current.id))) list.unshift(current)
  return list
})

const certId = computed({
  get: () => {
    const cert = selectedCert.value
    if (!cert) return ''
    return certOptions.value.some((item) => String(item.id) === String(cert.id)) ? String(cert.id) : ''
  },
  set: (value: string) => {
    if (!value) {
      form.pem = ''
      form.key = ''
      return
    }
    const cert = certOptions.value.find((item) => String(item.id) === value)
    if (cert && certUsable(cert)) {
      form.pem = cert.pem
      form.key = cert.key
    }
  }
})

function certLabel(cert: CertRow): string {
  const kind =
    cert.type === 1
      ? cert.source === 'upload'
        ? '上传'
        : '指定路径'
      : cert.type === 2
        ? 'DNS 验证'
        : '自动申请'
  const state =
    cert.fileState === 'missing' ? ' · 文件缺失' : cert.fileState === 'invalid' ? ' · 文件无效' : ''
  return `${cert.domain || '未命名'} · ${kind}${state}`
}

const certDaysLeft = computed(() => {
  const end = Number(selectedCert.value?.endTime ?? 0)
  if (!end) return null
  return Math.ceil((end - Date.now()) / 86400000)
})

/** 与证书页口径一致：过期显示"已过期 N 天"，15 天内预警 */
const certExpireText = computed(() => {
  const days = certDaysLeft.value
  if (days === null) return ''
  return days < 0 ? `已过期 ${Math.abs(days)} 天` : `剩 ${days} 天`
})

const certExpireTone = computed(() => {
  const days = certDaysLeft.value
  if (days === null) return 'unknown'
  if (days < 0) return 'expired'
  return days <= 15 ? 'warn' : 'ok'
})

const templateParamCache = new Map<string, ParamRow[]>()

/** 默认模板在创建时直接展开，避免未展开面板时把模板数误显示为参数数。 */
async function defaultParams(items: TemplateDefault[]): Promise<ParamRow[]> {
  const resolved = await Promise.all(
    items.map(async (item) => {
      const id = String(item.id ?? '')
      if (!id) return []
      if (!templateParamCache.has(id)) {
        try {
          const detail = await fetchTemplateDetail(id)
          templateParamCache.set(
            id,
            (detail.paramList ?? []).map((row) => ({
              name: String(row.name ?? ''),
              value: String(row.value ?? ''),
              position: row.position ?? 0
            }))
          )
        } catch {
          // 模板详情读取失败时保留引用，展开面板后 ParamTable 会再尝试
          return []
        }
      }
      return templateParamCache.get(id) ?? []
    })
  )

  const seen = new Set<string>()
  const result: ParamRow[] = []
  resolved.forEach((params, index) => {
    if (!params.length) {
      const item = items[index]
      result.push({
        name: '',
        value: '',
        position: 0,
        templateValue: item.id,
        templateName: item.name
      })
      return
    }
    for (const param of params) {
      const key = `${param.name}\u0000${param.value}`
      if (seen.has(key)) continue
      seen.add(key)
      result.push({ ...param })
    }
  })
  return result
}

const serverTemplates = computed(() =>
  templates.value.filter((item) => !item.def || item.def === 'server')
)

const locationTemplates = computed(() =>
  templates.value.filter((item) => !item.def || item.def === 'location')
)

const columns: ProColumn[] = [
  { key: 'domain', label: '域名 / 备注', slot: 'domain', minWidth: 260 },
  { key: 'ports', label: '监听端口 / 协议', slot: 'ports', minWidth: 260 },
  { key: 'target', label: '代理路径', slot: 'target', minWidth: 300 },
  { key: 'updated', label: '更新时间', slot: 'updated', minWidth: 100 },
  { key: 'enable', label: '状态', slot: 'enable', minWidth: 62, align: 'center' },
  { key: 'actions', label: '操作', slot: 'actions', width: 96, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '备注 / 域名 / 端口', width: 210 },
  {
    prop: 'enable',
    label: '状态',
    type: 'select',
    width: 112,
    options: [
      { label: '全部', value: 'all' },
      { label: '启用', value: '1' },
      { label: '停用', value: '0' }
    ]
  }
]

async function loadRows(
  params: { curr: number; limit: number; [key: string]: unknown },
  signal?: AbortSignal
) {
  const result = await fetchServerPage(
    {
      current: params.curr,
      limit: params.limit,
      keywords: String(params.keywords ?? ''),
      enable: String(params.enable ?? 'all'),
      proxyType: '0'
    },
    signal
  )
  return {
    count: result.count,
    curr: result.curr,
    limit: result.limit,
    records: result.records as unknown as Row[]
  }
}

function onSelectionChange(value: Row[]) {
  selection.value = value
}

function reload() {
  tableRef.value?.reload()
}

async function loadUpstreams() {
  await meta.ensureUpstreams('http')
}

async function loadMeta(force = false) {
  await Promise.all([meta.ensureLists(force), meta.ensureServerMeta(force)])
}

function resetForm() {
  clearErrors()
  Object.assign(form, {
    id: undefined,
    listen: '80',
    listenJson: '',
    serverName: '',
    descr: '',
    ssl: 0,
    http2: 0,
    rewrite: 0,
    rewriteListen: '',
    httpShare: 0,
    enable: true,
    pem: '',
    key: '',
    protocols: 'TLSv1.2 TLSv1.3',
    sslCiphers: DEFAULT_SSL_CIPHERS,
    proxyType: 0,
    denyAllow: 0,
    denyId: '',
    allowId: '',
    passwordId: ''
  })
  accessEnabled.value = false
  authEnabled.value = false
  serverParams.value = []
  locations.value = [{ path: '/', type: 0, value: 'http://127.0.0.1:8080/', params: [] }]
  preview.value = undefined
  previewError.value = ''
  schedulePreview()
}

async function openCreate() {
  editingId.value = undefined
  cloneMode.value = false
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    await Promise.all([loadUpstreams(), loadMeta(true)])
    serverParams.value = await defaultParams(serverDefaults.value)
    const firstLocation = locations.value[0]
    if (firstLocation) firstLocation.params = await defaultParams(locationDefaults.value)
    formDirty.value = false
    schedulePreview()
  } finally {
    loadingDetail.value = false
    await nextTick()
    dirtyReady.value = true
  }
}

function openServerParamImport() {
  serverParamExisting.value = serverParams.value.map((row) => row.name)
  serverParamImportVisible.value = true
}

function importServerParams(rows: ParsedParamRow[]) {
  const { added, updated, skipped } = mergeParsedParams(serverParams.value, rows)
  ElMessage.success(
    `已导入 Server 参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

function openLocationParamImport(index: number) {
  const location = locations.value[index]
  if (!location) return
  locationParamImportIndex.value = index
  locationParamExisting.value = (location.params ?? []).map((row) => row.name)
  locationParamImportVisible.value = true
}

function importLocationParams(rows: ParsedParamRow[]) {
  const location = locations.value[locationParamImportIndex.value]
  if (!location) return
  if (!location.params) location.params = []
  const { added, updated, skipped } = mergeParsedParams(location.params, rows)
  ElMessage.success(
    `已导入 location 参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

function parseParams(json?: string): ParamRow[] {
  try {
    const raw = JSON.parse(json || '[]')
    if (!Array.isArray(raw)) return []
    return raw.map((item: Record<string, unknown>) => ({
      name: String(item.name ?? ''),
      value: String(item.value ?? ''),
      position: Number(item.position ?? 0),
      templateValue: item.templateValue ? String(item.templateValue) : undefined,
      templateName: item.templateName ? String(item.templateName) : undefined
    }))
  } catch {
    return []
  }
}

function locationPayload(loc: LocationDraft): LocationModel {
  const { params, paramsOpen, ...rest } = loc
  return { ...rest, locationParamJson: JSON.stringify(params ?? []) } as LocationModel
}

const { preview, previewLoading, previewError, schedulePreview, cancelPreview, loadPreview, copyPreview } =
  useProxyPreview({
    visible,
    viewMode,
    fetch: () =>
      previewServer({
        server: { ...form },
        paramJson: JSON.stringify(serverParams.value),
        locations: locations.value.map((loc) => locationPayload(loc))
      })
  })

async function copyDomain(domain: string) {
  if (!domain) return
  if (await copyText(domain)) {
    ElMessage.success(`已复制域名：${domain}`)
  } else {
    ElMessage.warning('复制失败，请手动选择域名')
  }
}

watch(
  [form, locations, serverParams],
  () => {
    if (visible.value && dirtyReady.value) formDirty.value = true
  },
  { deep: true }
)

// 只有预览视图打开时才深度遍历表单生成变更签名，配置视图下不监听大表单
const previewSignature = computed(() =>
  visible.value && viewMode.value !== 'config'
    ? JSON.stringify([form, locations.value, serverParams.value])
    : ''
)
watch(previewSignature, (signature, previous) => {
  if (!signature) {
    cancelPreview()
    return
  }
  if (!previous) void loadPreview()
  else schedulePreview()
})

/** 有未保存修改时，关闭弹窗前先确认 */
function requestClose() {
  if (!formDirty.value) {
    visible.value = false
    return
  }
  ElMessageBox.confirm('当前修改尚未保存，关闭后将丢失。确认关闭？', '放弃修改', {
    type: 'warning',
    confirmButtonText: '放弃修改',
    cancelButtonText: '继续编辑'
  })
    .then(() => {
      formDirty.value = false
      visible.value = false
    })
    .catch(() => undefined)
}

function beforeDialogClose(done: () => void) {
  if (!formDirty.value) {
    done()
    return
  }
  ElMessageBox.confirm('当前修改尚未保存，关闭后将丢失。确认关闭？', '放弃修改', {
    type: 'warning',
    confirmButtonText: '放弃修改',
    cancelButtonText: '继续编辑'
  })
    .then(() => {
      formDirty.value = false
      done()
    })
    .catch(() => undefined)
}

onBeforeUnmount(() => {
  cancelPreview()
})

/** keep-alive 缓存页面时，离开路由要收起所有弹窗 */
onDeactivated(() => {
  cancelPreview()
  visible.value = false
  portVisible.value = false
  importVisible.value = false
  importResultVisible.value = false
  batchCertVisible.value = false
})
/** 端口检测：一次性读取本机监听表，检测其他进程是否占用了反向代理端口 */
async function checkPorts() {
  checkingPorts.value = true
  try {
    const result = await testServerPorts('0')
    portChecked.value = result.checked
    portIgnored.value = result.ignored
    portConflicts.value = result.occupied
    portOk.value = result.occupied.length === 0
  } catch (error) {
    portChecked.value = []
    portIgnored.value = 0
    portConflicts.value = [
      {
        listen: '',
        address: (error as Error).message || '检测失败，请稍后重试'
      }
    ]
    portOk.value = false
  } finally {
    checkingPorts.value = false
    portVisible.value = true
  }
}

function openImport() {
  importFileList.value = []
  importVisible.value = true
}

function removeImportFile(uid?: number) {
  if (uid === undefined) return
  importFileList.value = importFileList.value.filter((item) => item.uid !== uid)
}

async function doImport() {
  const files = importFileList.value
    .map((item) => item.raw)
    .filter((file): file is UploadRawFile => file instanceof File)
  if (files.length === 0) {
    ElMessage.warning('请选择配置文件')
    return
  }

  const confirmed = await ElMessageBox.confirm(
    `将解析选中的 ${files.length} 个文件中的 server 块；相同监听端口和域名的配置会自动跳过。确认继续？`,
    '开始导入',
    { type: 'warning', confirmButtonText: '导入', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return

  importing.value = true
  try {
    const result = await importServerFiles(files)
    importVisible.value = false
    importFileList.value = []
    reload()
    const skipped = result.skipped ?? []
    if (skipped.length) {
      importResult.count = result.count
      importResult.skipped = skipped.length
      importSkipped.value = skipped
      importResultVisible.value = true
    } else {
      ElMessage.success(`已从 ${result.files} 个文件导入 ${result.count} 个 server`)
    }
  } catch (error) {
    ElMessage.error((error as Error).message || '导入失败：无法解析配置文件')
  } finally {
    importing.value = false
  }
}

async function openEdit(row: Row) {
  editingId.value = String(row.id)
  cloneMode.value = false
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    const detail = await fetchServerDetail(String(row.id))
    Object.assign(form, detail.server ?? {})
    if (!form.listenJson) {
      form.listenJson = serializeListenBindings(
        bindingsFromLegacy({
          listen: form.listen ?? '',
          ssl: Number(form.ssl) || 0,
          rewriteListen: form.rewriteListen ?? '',
          httpShare: Number(form.httpShare) || 0
        })
      )
    }
    accessEnabled.value = [1, 2, 3].includes(Number(form.denyAllow ?? 0))
    authEnabled.value = Boolean(form.passwordId)
    if (!form.sslCiphers) form.sslCiphers = DEFAULT_SSL_CIPHERS
    serverParams.value = parseParams(detail.paramJson)
    locations.value = (detail.locationList ?? []).map((loc) => ({
      ...loc,
      type: loc.type ?? 0,
      rootType: loc.rootType || 'root',
      returnPath: loc.returnPath ?? 1,
      params: parseParams(loc.locationParamJson),
      paramsOpen: false
    }))
    if (form.enable === undefined) form.enable = true
    await Promise.all([loadUpstreams(), loadMeta(true)])
    schedulePreview()
    formDirty.value = false
  } catch (error) {
    ElMessage.error((error as Error).message || '读取详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    await nextTick()
    dirtyReady.value = true
  }
}

/** 克隆时给每个域名加后缀：a.com b.com -> a.com-copy b.com-copy */
function copyServerName(value?: string): string {
  return String(value ?? '')
    .split(/\s+/)
    .filter(Boolean)
    .map((name) => `${name}-copy`)
    .join(' ')
}

/**
 * 克隆：复制 server + location + 参数，但丢掉所有主键，保存时走新增。
 * 每个域名自动加 `-copy` 后缀，避免和原配置在同一端口上重名；
 * 监听端口保持不变，由用户确认后再保存。
 */
async function openClone(row: Row) {
  editingId.value = undefined
  cloneMode.value = true
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    const detail = await fetchServerDetail(String(row.id))
    const server = { ...(detail.server ?? {}) } as ServerModel
    delete server.id
    server.serverName = copyServerName(server.serverName)
    // 克隆出来的 server 不能再抢 default_server，否则同一端口会出现两个默认站点
    server.def = 0
    server.descr = server.descr ? `${server.descr}（副本）` : '（副本）'

    Object.assign(form, server)
    accessEnabled.value = [1, 2, 3].includes(Number(form.denyAllow ?? 0))
    authEnabled.value = Boolean(form.passwordId)
    if (!form.sslCiphers) form.sslCiphers = DEFAULT_SSL_CIPHERS
    serverParams.value = parseParams(detail.paramJson)
    locations.value = (detail.locationList ?? []).map((loc) => ({
      ...loc,
      id: undefined,
      serverId: undefined,
      type: loc.type ?? 0,
      rootType: loc.rootType || 'root',
      returnPath: loc.returnPath ?? 1,
      params: parseParams(loc.locationParamJson),
      paramsOpen: false
    }))
    if (form.enable === undefined) form.enable = true
    await Promise.all([loadUpstreams(), loadMeta(true)])
    schedulePreview()
    formDirty.value = false
    ElMessage.info('已克隆配置，请确认域名和监听端口后保存')
  } catch (error) {
    ElMessage.error((error as Error).message || '读取详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    await nextTick()
    dirtyReady.value = true
  }
}

async function addLocation() {
  locations.value.push({
    path: '/',
    type: 0,
    value: 'http://127.0.0.1:8080/',
    params: await defaultParams(locationDefaults.value),
    paramsOpen: false
  })
}

function toggleLocParams(loc: LocationDraft) {
  if (!loc.params) loc.params = []
  loc.paramsOpen = !loc.paramsOpen
}

/** 列表展示用：多端口拆分并优先按数字升序排列。 */
function comparePort(a: string, b: string): number {
  const na = Number(a)
  const nb = Number(b)
  if (Number.isFinite(na) && Number.isFinite(nb)) return na - nb
  return a.localeCompare(b)
}

interface ListenItem {
  port: string
  protocol: 'HTTP' | 'HTTPS'
  jump?: boolean
}

/** 列表展示用：每个端口带上协议，HTTP 跳转/共用端口也包含在内。 */
function listenItems(row: Row): ListenItem[] {
  const items = new Map<string, ListenItem>()
  for (const port of listenPorts(row.listen)) {
    items.set(port, { port, protocol: row.ssl && port !== '80' ? 'HTTPS' : 'HTTP' })
  }
  for (const port of listenPorts(row.rewriteListen)) {
    items.set(port, { port, protocol: 'HTTP', jump: Boolean(row.rewrite) })
  }
  return [...items.values()].sort((a, b) => {
    const rank = a.protocol === b.protocol ? 0 : a.protocol === 'HTTP' ? -1 : 1
    return rank || comparePort(a.port, b.port)
  })
}

/* ---------------- 字段级校验 ---------------- */

const errors = reactive<Record<string, string>>({})

/** 监听区（含 HTTP 行）的错误统一显示在分组下面、开关上面 */
const listenError = computed(
  () => errors.listen || errors.listenIp || errors.rewriteListen || errors.rewriteIp || ''
)

function locKey(index: number, field: string): string {
  return `loc-${index}-${field}`
}

function clearError(key: string): void {
  delete errors[key]
}

function clearErrors(): void {
  for (const key of Object.keys(errors)) delete errors[key]
}

interface ValidationIssue {
  key: string
  message: string
}

function isPort(value: string): boolean {
  return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= 65535
}

/** 监听 IP 只做基本校验：允许 IPv4 / IPv6（可带方括号），拒绝空白和配置分隔符 */
function validateListenIp(ip: string): string {
  const bare = ip.replace(/^\[|\]$/g, '')
  if (/\s/.test(ip) || /[;{}]/.test(ip)) return '监听 IP 不能包含空格、分号或花括号'
  if (!/^[0-9A-Za-z.:-]+$/.test(bare)) return '监听 IP 格式不正确，例如 0.0.0.0 或 [::]'
  return ''
}

/**
 * 一次收集所有字段错误，红框落在字段上；返回第一条用于提示与聚焦。
 * 以前只弹一条 toast，8 个必填项要试 8 次才知道全貌。
 */
function validate(): ValidationIssue | null {
  clearErrors()
  const issues: ValidationIssue[] = []
  const push = (key: string, message: string) => {
    if (!errors[key]) errors[key] = message
    issues.push({ key, message })
  }

  const serverName = String(form.serverName ?? '').trim()
  if (!serverName) {
    push('serverName', '请填写域名')
  } else {
    const names = serverName.split(/[\s,]+/).filter(Boolean)
    const bad = names.find((name) => /[;{}#]/.test(name) || name.length > 253)
    if (bad) push('serverName', `域名「${bad}」包含非法字符（; { } #）`)
  }

  const bindingIssue = checkHttpBindings(
    bindings.value,
    { rewrite: Number(form.rewrite) || 0, httpShare: Number(form.httpShare) || 0 },
    isPort,
    validateListenIp
  )
  if (bindingIssue) push(bindingIssue.key, bindingIssue.message)

  if (form.ssl === 1) {
    if (!protocolVersions.value.length) push('protocols', '请至少勾选一个 SSL 协议版本')
    if (!String(form.pem ?? '').trim() || !String(form.key ?? '').trim()) {
      push('pem', '请选择已有证书')
    } else if (selectedCert.value && !selectedCertUsable.value) {
      push(
        'pem',
        selectedCert.value.fileState === 'missing'
          ? '所选证书文件缺失，请重新选择证书或到「证书管理」修复'
          : '所选证书文件无效，请重新选择证书或到「证书管理」修复'
      )
    }
  }

  if (accessEnabled.value) {
    if (showDenyList.value && !String(form.denyId ?? '').trim()) {
      push('denyId', '请选择黑名单')
    }
    if (showAllowList.value && !String(form.allowId ?? '').trim()) {
      push('allowId', '请选择白名单')
    }
  }

  if (authEnabled.value && !String(form.passwordId ?? '').trim()) {
    push('passwordId', '请选择用户账号')
  }

  locations.value.forEach((loc, index) => {
    const path = String(loc.path ?? '').trim()
    if (!path) {
      push(locKey(index, 'path'), '请填写代理路径')
    } else if (/[;{}]/.test(path)) {
      push(locKey(index, 'path'), '代理路径不能包含 ; { }')
    }

    if (loc.type === 0) {
      const value = String(loc.value ?? '').trim()
      if (!value) push(locKey(index, 'value'), '请填写转发地址')
      else if (!/^https?:\/\//i.test(value)) push(locKey(index, 'value'), '转发地址需以 http:// 或 https:// 开头')
    } else if (loc.type === 1) {
      const rootPath = String(loc.rootPath ?? '').trim()
      // nginx 的 root/alias 允许相对路径（相对 prefix），导入的旧配置里很常见
      if (!rootPath) push(locKey(index, 'rootPath'), '请选择或填写站点目录')
    } else if (loc.type === 2) {
      if (!loc.upstreamId) push(locKey(index, 'upstreamId'), '请选择负载均衡')
    } else if (loc.type === 4) {
      const url = String(loc.returnUrl ?? '').trim()
      if (!url) push(locKey(index, 'returnUrl'), '请填写重定向地址')
      else if (!/^https?:\/\//i.test(url)) push(locKey(index, 'returnUrl'), '重定向地址需以 http:// 或 https:// 开头')
    }
  })

  return issues[0] ?? null
}

function focusField(key: string): void {
  const direct: Record<string, string> = {
    serverName: '[data-field="serverName"]',
    listen: '[data-field="listen"]',
    listenIp: '[data-field="listenIp"]',
    rewriteListen: '[data-field="rewriteListen"]',
    rewriteIp: '[data-field="rewriteIp"]',
    pem: '[data-field="cert"]',
    key: '[data-field="cert"]',
    protocols: '[data-field="protocols"]',
    passwordId: '[data-field="passwordId"]',
    denyId: '[data-field="denyId"]',
    allowId: '[data-field="allowId"]'
  }
  const root = document.querySelector<HTMLElement>('.server-dialog')
  if (!root) return
  const selector = direct[key]
  const container =
    (selector ? root.querySelector<HTMLElement>(selector) : null) ??
    root.querySelector<HTMLElement>(`[data-error-key="${key}"]`)
  if (!container) return
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  container.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' })
  const input = container.matches('input, textarea')
    ? container
    : container.querySelector<HTMLElement>('input, textarea')
  input?.focus({ preventScroll: true })
}

async function submit() {
  const issue = validate()
  if (issue) {
    ElMessage.warning(issue.message)
    await nextTick()
    focusField(issue.key)
    return
  }

  saving.value = true
  try {
    await saveServer({
      server: { ...form },
      paramJson: JSON.stringify(serverParams.value),
      locations: locations.value.map((loc) => locationPayload(loc))
    })
    ElMessage.success('已保存，记得到「配置上线」页点一次「上线并重载」让 nginx 生效')
    formDirty.value = false
    visible.value = false
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function toggleEnable(row: Row, value: boolean) {
  try {
    await setServerEnable(String(row.id), value)
    row.enable = value
    ElMessage.success(value ? '已启用' : '已停用')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(
    `确认删除「${row.serverName || row.listen}」？`,
    '删除确认',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return

  try {
    await deleteServer(String(row.id))
    ElMessage.success('已删除')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

async function removeSelected() {
  const rows = [...selection.value]
  const confirmed = await ElMessageBox.confirm(
    `确认删除选中的 ${rows.length} 条配置？`,
    '批量删除',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return

  const result = await batchRemove(
    rows,
    (row) => deleteServer(String(row.id)),
    (row) => String(row.serverName || row.listen || '未命名'),
    '条配置'
  )
  await reportBatchResult(result, '条配置')
  selection.value = []
  reload()
}

function onBatchCertApplied(result: BatchCertResult) {
  const updated = Number(result.updated ?? 0)
  const skipped = Number(result.skipped ?? 0)
  if (updated > 0) {
    ElMessage.success(
      skipped > 0
        ? `已为 ${updated} 条反向代理更新证书引用，跳过 ${skipped} 条未开启 HTTPS 的代理`
        : `已为 ${updated} 条反向代理更新证书引用`
    )
  } else {
    ElMessage.warning('未更新任何证书引用')
  }
  selection.value = []
  reload()
}


</script>

<style scoped lang="scss">
/* 列表数据行 hover 反馈 */
.pro-list :deep(.el-table__body tr:hover > td.el-table__cell) {
  background-color: #f9fafb;
}

.domain-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: flex-start;
  min-width: 0;
}

.domain-main {
  display: flex;
  gap: 5px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}

.domain-name {
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  color: #101828;
  letter-spacing: -0.008em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.domain-descr {
  max-width: 100%;
  overflow: hidden;
  font-size: 11px;
  line-height: 1.45;
  color: #98a2b3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.copy-domain {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 19px;
  height: 19px;
  padding: 0;
  font-size: 11px;
  color: #b6c0ce;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
  opacity: 0.65;
  transition:
    color 0.16s ease,
    background-color 0.16s ease,
    opacity 0.16s ease;

  &:hover {
    color: var(--primary);
    background: var(--primary-soft);
    opacity: 1;
  }
}

.port-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.port-chip {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 2px 8px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.4;
  color: #344054;
  white-space: nowrap;
  background: #f2f4f7;
  border: 1px solid #e9ecf1;
  border-radius: 999px;
}

/* HTTPS 用绿色低风险胶囊凸显，其余协议保持中性灰 */
.port-chip.is-https {
  color: #15803d;
  background: #ecfdf3;
  border-color: #bbf7d0;
}

.port-sep {
  color: #b6c0ce;
}

.port-chip.is-https .port-sep {
  color: #86cb9f;
}

.port-protocol {
  font-size: 9.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: #667085;
}

.port-chip.is-https .port-protocol {
  color: #15803d;
}

.port-jump-icon {
  font-size: 11px;
  color: #98a2b3;
  cursor: help;
}

.port-jump-icon:hover {
  color: #667085;
}

/* 弹窗固定为视口高度：头/底部按钮不动，只有表单区内部滚动 */
:global(.server-dialog) {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 8vh);
  max-height: calc(100vh - 8vh);
  margin-bottom: 0 !important;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

:global(.server-dialog .el-dialog__header) {
  flex: none;
  padding: 20px 24px;
  margin: 0;
  border-bottom: 1px solid #e5e7eb;
}

:global(.server-dialog .el-dialog__title) {
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

:global(.server-dialog .el-dialog__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
  overflow: hidden;
}

:global(.server-dialog .el-dialog__footer) {
  flex: none;
  padding: 16px 24px;
  border-top: 1px solid #e5e7eb;
}

.view-tabs {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 0;
  align-items: center;
  padding: 0 24px;
  background: #fafafa;
  border-bottom: 1px solid #e5e7eb;
}

.view-tab {
  padding: 12px 16px;
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;
  transition:
    color 0.16s ease,
    border-color 0.16s ease;

  &:hover {
    color: #344054;
  }

  &.active {
    color: #4f46e5;
    border-bottom-color: #4f46e5;
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.45);
    outline-offset: -2px;
  }
}

.edit-layout {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 3fr) minmax(360px, 2fr);
  grid-template-rows: minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
}

.edit-layout.view-config {
  grid-template-columns: 1fr;
}

.edit-layout.view-config .edit-preview {
  display: none;
}

.edit-layout.view-preview {
  grid-template-columns: 1fr;
}

.edit-layout.view-preview .edit-main {
  display: none;
}

.edit-layout.view-preview .edit-preview {
  border-left: 0;
}

.edit-main {
  min-width: 0;
  min-height: 0;
  padding: 24px 26px 28px;
  overflow: auto;
  background: #fff;
}

.edit-form {
  display: flex;
  flex-direction: column;
  gap: 0;

  :deep(.el-form-item) {
    margin-bottom: 18px;
  }

  :deep(.el-form-item__label) {
    padding-bottom: 6px;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.45;
    color: #6b7280;
  }

  :deep(.el-input__wrapper),
  :deep(.el-textarea__inner),
  :deep(.el-select__wrapper) {
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    box-shadow: none !important;
    transition:
      border-color 0.18s ease,
      box-shadow 0.18s ease;
  }

  :deep(.el-input__wrapper),
  :deep(.el-select__wrapper) {
    min-height: 36px;
  }

  :deep(.el-input__wrapper:hover),
  :deep(.el-select__wrapper:hover),
  :deep(.el-textarea__inner:hover) {
    border-color: #d1d5db;
  }

  :deep(.el-input__wrapper.is-focus),
  :deep(.el-select__wrapper.is-focused),
  :deep(.el-textarea__inner:focus) {
    border-color: rgba(79, 70, 229, 0.55);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
  }
}

.listen-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.listen-row {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  min-height: 42px;
  padding: 3px 12px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.listen-row:hover {
  border-color: #d1d5db;
}

.listen-row:focus-within {
  border-color: rgba(99, 102, 241, 0.55);
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
}

.listen-row.is-error {
  border-color: #f04438;
}

.listen-row.is-error:focus-within {
  border-color: #f04438;
  box-shadow: 0 0 0 3px rgba(240, 68, 56, 0.12);
}

.listen-proto {
  flex: none;
  width: 46px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: #667085;
  text-align: center;
}

.listen-proto.is-https {
  color: #067647;
}

.listen-ip {
  flex: 0 0 200px;
  min-width: 120px;
}

.listen-row :deep(.el-input__wrapper) {
  min-height: 32px;
  padding: 0;
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.listen-row :deep(.el-input__wrapper.is-focus) {
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.listen-row :deep(.el-input__inner) {
  height: 32px;
  font-size: 13px;
  color: #1f2937;
  font-variant-numeric: tabular-nums;
}

.listen-row :deep(.el-input__inner::placeholder) {
  font-size: 12px;
  color: #98a2b3;
}

.listen-ports {
  flex: 1;
  min-width: 0;
}

.listen-divider {
  flex: none;
  width: 1px;
  height: 20px;
  background: #d0d5dd;
}

.listen-colon {
  flex: none;
  font-weight: 600;
  color: #94a3b8;
}

.listen-error {
  width: 100%;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.4;
  color: #f04438;
}

.listen-field {
  :deep(.el-form-item__label) {
    display: flex;
    width: 100%;
    align-items: center;
  }
}

.listen-label {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.http-add-btn {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 1px dashed #d0d5dd;
  border-radius: 999px;
  transition:
    color 0.15s ease,
    background 0.15s ease,
    border-color 0.15s ease;

  .el-icon {
    font-size: 11px;
  }

  &:hover,
  &:focus-visible {
    color: var(--primary);
    background: var(--primary-soft);
    border-color: rgba(99, 102, 241, 0.45);
    outline: none;
  }
}

.listen-remove {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  color: #b3bcc9;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.listen-remove:hover {
  color: #d92d20;
  background: #fef3f2;
}

.listen-remove:focus-visible {
  outline: 2px solid rgba(99, 102, 241, 0.45);
  outline-offset: 1px;
}

/* 与 HTTP 行的移除按钮等宽，保证两行端口区域左右对齐 */
.listen-remove-spacer {
  flex: none;
  width: 24px;
  height: 24px;
}

.http-options {
  display: flex;
  flex-direction: column;
  width: 100%;
  gap: 6px;
  align-items: flex-start;
  padding-left: 12px;
  margin-top: 10px;
}

.http-option {
  display: flex;
  gap: 8px;
  align-items: center;
}

.http-option-label {
  font-size: 12px;
  color: #475569;
}

.http-option.is-disabled .http-option-label {
  color: #98a2b3;
}

.protocol-group {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
}

.protocol-group :deep(.el-checkbox) {
  margin-right: 0;
}

.cert-form-item :deep(.el-form-item__label) {
  width: 100%;
}

.cert-label-row {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.cert-picker-row {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.cert-select {
  flex: 1;
  min-width: 0;
}

.cert-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  white-space: nowrap;
  border-radius: 999px;
  color: #15803d;
  background: #ecfdf3;
}

.cert-pill.is-warn {
  color: #b45309;
  background: #fffbeb;
}

.cert-pill.is-expired {
  color: #b91c1c;
  background: #fef2f2;
}

.cert-pill.is-unknown {
  color: #667085;
  background: #f2f4f7;
}

.cert-pill.is-invalid {
  color: #b91c1c;
  background: #fef2f2;
}

.cert-paths {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 10px;
  margin: -8px 0 18px;
  overflow: hidden;
  background: #f9fafb;
  border-radius: 6px;
}

.cert-path {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 11px;
  line-height: 1.6;
  color: #667085;
}

.cert-path-label {
  flex: none;
  width: 26px;
  font-size: 10px;
  font-weight: 600;
  color: #98a2b3;
  text-transform: uppercase;
}

.cert-path-value {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.form-card {
  padding: 0 0 26px;
  overflow: visible;
  background: transparent;
  border: 0;
  border-radius: 0;

  & + .form-card {
    padding-top: 26px;
    border-top: 1px solid #eef2f6;
  }

  &:last-child {
    padding-bottom: 0;
  }
}

.sec-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 0 0 18px;
  background: transparent;
  border: 0;

  &::before {
    flex: none;
    width: 4px;
    height: 16px;
    content: '';
    background: #4f46e5;
    border-radius: 2px;
  }
}

.sec-icon {
  display: none;
}

.sec-title {
  font-size: 15px;
  font-weight: 600;
  color: #101828;
}

.sec-count {
  min-width: 22px;
  padding: 2px 8px;
  margin-left: 2px;
  font-size: 11px;
  font-weight: 500;
  color: #667085;
  text-align: center;
  background: #f2f4f7;
  border-radius: 999px;
}

.sec-switch {
  display: flex;
  gap: 9px;
  align-items: center;
  margin-left: auto;
}

.add-rule-foot {
  padding: 16px 0 0;
}

.add-rule-end {
  width: 100%;
  height: 36px;
  font-size: 12px;
  font-weight: 500;
  color: #4f46e5;
  background: #fff;
  border: 1px dashed #c7d2fe;
  border-radius: 6px;
}

.add-rule-end:hover,
.add-rule-end:focus {
  color: #4338ca;
  background: #eef2ff;
  border-color: #a5b4fc;
}

.sec-body {
  padding: 0;
}

.params-body {
  padding: 0;
}

.access-note {
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.55;
}

.grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
  align-items: start;
}

.target-list {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-left: 34px;
}

.target-list::before {
  position: absolute;
  top: 12px;
  bottom: 12px;
  left: 11px;
  width: 2px;
  content: '';
  background: #e5e7eb;
  border-radius: 2px;
}

.target-card {
  position: relative;
  min-width: 0;
}

.target-index {
  position: absolute;
  top: 16px;
  left: -34px;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 11px;
  font-weight: 600;
  color: #4f46e5;
  background: #eef2ff;
  border: 2px solid #fff;
  border-radius: 50%;
  box-shadow: 0 0 0 2px #e5e7eb;
}

.target-card-inner {
  padding: 16px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.target-card:hover .target-card-inner {
  border-color: #d1d5db;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.035);
}

.target-head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  min-width: 0;
}

.location-field {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.location-box {
  display: flex;
  align-items: center;
  height: 38px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.location-box:focus-within {
  border-color: rgba(79, 70, 229, 0.55);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
}

.location-prefix {
  display: flex;
  flex: none;
  align-items: center;
  height: 100%;
  padding: 0 10px;
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 12px;
  font-weight: 600;
  color: #4f46e5;
  background: #f9fafb;
  border-right: 1px solid #e5e7eb;
}

.target-path {
  flex: 1;
  min-width: 0;
}

.location-box :deep(.el-input__wrapper) {
  min-height: 36px;
  padding: 0 10px;
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.location-box :deep(.el-input__inner) {
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 13px;
  color: #1f2937;
}

.target-type {
  flex: none;
  width: 200px;
}

.target-type :deep(.el-select__wrapper) {
  min-height: 38px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  box-shadow: none;
}

.target-type :deep(.el-select__wrapper:hover) {
  border-color: #d1d5db;
}

.target-type :deep(.el-select__wrapper.is-focused) {
  border-color: rgba(79, 70, 229, 0.55);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
}

.target-remove {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  margin-top: 3px;
  font-size: 14px;
  color: #cbd5e1;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.target-remove:hover {
  color: #d92d20;
  background: #fef3f2;
}

.target-remove:focus-visible {
  color: #d92d20;
  outline: 2px solid rgba(217, 45, 32, 0.35);
  outline-offset: 1px;
}

.target-body {
  margin-top: 14px;
}

.target-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;

  :deep(.el-input),
  :deep(.el-select) {
    width: 100%;
  }
}

.field-label {
  font-size: 12px;
  color: #6b7280;
}

.field-error {
  font-size: 11px;
  line-height: 1.4;
  color: #dc2626;
}

.target-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
}

.field-wide {
  grid-column: 1 / -1;
}

.target-params-panel {
  margin-top: 16px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
}

.params-toggle {
  display: flex;
  gap: 7px;
  align-items: center;
  width: 100%;
  height: 38px;
  padding: 0 12px;
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  color: #4f46e5;
  text-align: left;
  cursor: pointer;
  background: #fcfcfd;
  border: 0;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.params-toggle:hover {
  background: #f9fafb;
}

.params-toggle:focus-visible {
  outline: 2px solid rgba(79, 70, 229, 0.45);
  outline-offset: -2px;
}

.params-toggle .grow {
  flex: 1;
}

.param-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  height: auto;
  padding: 0;
  font-size: 11px;
  font-weight: 500;
  color: #98a2b3;
  background: transparent;
  border-radius: 0;
}

.param-arrow {
  font-size: 10px;
  color: #9ca3af;
  transition: transform 0.2s ease;
}

.param-arrow.open {
  transform: rotate(180deg);
}

.target-params-panel.is-open .params-toggle {
  background: #fafafa;
  border-bottom: 1px solid #eef2f6;
}

.target-params {
  padding: 6px 12px 12px;
}

.edit-preview {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 0;
  overflow: hidden;
  color: #d4d4d4;
  background: #1e1e1e;
  border: 0;
  border-left: 1px solid #333;
  border-radius: 0;
}

.pv-hd {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  height: 48px;
  padding: 0 16px;
  background: #252526;
  border-bottom: 1px solid #333;
}

.pv-title {
  font-size: 13px;
  font-weight: 600;
  color: #e6edf7;
}

.pv-live {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 6px;
  font-size: 10px;
  font-weight: 500;
  color: #34d399;
  background: rgba(52, 211, 153, 0.1);
  border: 1px solid rgba(52, 211, 153, 0.2);
  border-radius: 4px;
}

.pv-live-dot {
  width: 5px;
  height: 5px;
  background: #34d399;
  border-radius: 50%;
  animation: pv-pulse 1.8s ease-in-out infinite;
}

@keyframes pv-pulse {
  0%,
  100% {
    opacity: 0.4;
    transform: scale(0.9);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

.pv-hd :deep(.el-button.is-link) {
  padding: 2px 5px;
  font-size: 11px;
  color: #a1a1aa;
}

.pv-hd :deep(.el-button.is-link:hover) {
  color: #fff;
}

.pv-file {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 9px 16px;
  margin: 0;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-bottom: 1px solid #2a2a2a;
}

.pv-code {
  flex: 1;
  min-height: 0;
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
  color: #d4d4d4;
  white-space: pre;
  background: #1e1e1e;
  border-radius: 0;
}

.pv-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding: 24px;
  font-size: 12px;
  color: #71717a;
  text-align: center;
}

.pv-extra {
  flex: none;
  padding: 8px 16px;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-top: 1px solid #333;
}

@media (max-width: 1100px) {
  .edit-layout {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr);
  }

  .edit-layout.view-both {
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  }

  .edit-main {
    padding: 22px 20px;
  }

  .edit-preview {
    min-height: 0;
    border-top: 1px solid #333;
    border-left: 0;
  }
}

@media (max-width: 720px) {
  .grid-2,
  .target-grid {
    grid-template-columns: 1fr;
  }

  .edit-main {
    padding: 20px 16px;
  }

  .target-head {
    padding: 8px 10px;
  }

  .target-path-wrap {
    flex: 1 1 100%;
  }

  .target-type {
    width: 100%;
  }

  .edit-layout {
    height: auto;
    min-height: 0;
  }

  .edit-preview {
    min-height: 240px;
  }
}

.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
  align-items: start;
}

.port-result {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  font-size: 13px;

  .el-icon {
    flex: none;
    margin-top: 2px;
    font-size: 20px;
  }

  &.ok .el-icon {
    color: var(--ok);
  }

  &.bad .el-icon {
    color: var(--warn);
  }
}

.port-title {
  margin-bottom: 6px;
  font-weight: 600;
}

.port-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}

.port-tag-addr {
  font-family: ui-monospace, Consolas, monospace;
}

.port-tag-proc {
  margin-left: 4px;
  color: var(--app-text-2);
}

.port-tip {
  line-height: 1.6;
}

.import-upload :deep(.el-upload-dragger) {
  padding: 22px 12px;
}

.import-upload :deep(.el-icon--upload) {
  margin-bottom: 8px;
  font-size: 42px;
}

.import-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.import-file-tag {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;

  :deep(.el-tag__content) {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.import-note {
  margin-top: 10px;
  font-size: 12px;
}

.import-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.result-summary {
  font-size: 13px;
  color: var(--app-text-2);
}

.skipped-list {
  max-height: 300px;
  overflow: auto;
  border: 1px solid var(--app-line);
  border-radius: 8px;
}

.skip-row {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 9px 12px;

  & + & {
    border-top: 1px solid var(--app-line);
  }
}

.skip-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.skip-reason {
  flex: none;
  font-size: 11px;
  color: var(--app-text-2);
}

.cipher-input :deep(.el-textarea__inner) {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
}

code {
  padding: 1px 5px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  background: var(--app-line);
  border-radius: 4px;
}

/* 放在所有网格定义之后，避免被 .grid-2 的源顺序覆盖 */
@media (max-width: 720px) {
  .grid-2,
  .target-grid {
    grid-template-columns: 1fr;
  }

  /* 弹窗正文自己滚动，保证底部的取消/保存始终可见 */
  :global(.server-dialog .el-dialog__body) {
    max-height: calc(100vh - 190px);
    overflow: auto;
  }

  .edit-layout {
    max-height: none;
  }

  /* 窄屏时 IP 与端口标签上下排，冒号没有意义 */
  .listen-row {
    flex-wrap: wrap;
    row-gap: 2px;
  }

  .listen-ip {
    flex: 1 1 0;
    width: auto;
  }

  .listen-ports {
    flex: 1 1 100%;
  }

  .listen-colon {
    display: none;
  }
}

@media (max-width: 820px) {
  .view-tabs {
    overflow-x: auto;
    padding: 0 16px;
  }

  .edit-main {
    padding: 18px 16px 24px;
  }

  .target-list {
    padding-left: 30px;
  }

  .target-list::before {
    left: 9px;
  }

  .target-index {
    left: -30px;
  }

  .target-head {
    flex-wrap: wrap;
  }

  .location-field {
    flex: 1 0 100%;
  }

  .target-type {
    flex: 1;
    width: auto;
  }

  .target-remove {
    margin-left: auto;
  }

  .target-grid {
    grid-template-columns: 1fr;
  }
}
</style>
