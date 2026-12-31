<template>
  <span class="hint-tip-wrap" :class="`tone-${tone}`">
    <span v-if="label" class="hint-tip-label">{{ label }}</span>
    <el-popover
      placement="bottom-start"
      :width="width"
      trigger="click"
      :offset="6"
      popper-class="hint-tip-popper"
    >
      <template #reference>
        <button
          type="button"
          class="hint-tip"
          :aria-label="ariaLabel || title || label || '提示'"
          @click.stop
        >
          <el-icon class="hint-tip-icon">
            <WarningFilled v-if="tone === 'warning'" />
            <InfoFilled v-else />
          </el-icon>
        </button>
      </template>
      <div class="hint-tip-panel">
        <div v-if="title" class="hint-tip-title">{{ title }}</div>
        <div v-if="$slots.default" class="hint-tip-body"><slot /></div>
      </div>
    </el-popover>
  </span>
</template>

<script setup lang="ts">
import { InfoFilled, WarningFilled } from '@element-plus/icons-vue'

withDefaults(
  defineProps<{
    label?: string
    title?: string
    tone?: 'info' | 'warning' | 'muted'
    width?: number | string
    ariaLabel?: string
  }>(),
  { tone: 'info', width: 380 }
)
</script>

<style scoped lang="scss">
.hint-tip-wrap {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  vertical-align: middle;
}

.hint-tip-label {
  font-size: 12px;
  font-weight: 400;
  line-height: 1.45;
  color: #475569;
  white-space: nowrap;
}

.hint-tip-wrap.tone-warning .hint-tip-label {
  color: #93370d;
}

.hint-tip {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  padding: 0;
  font: inherit;
  line-height: 1;
  cursor: pointer;
  background: #f8fafc;
  border: 1px solid #e4e7ec;
  border-radius: 50%;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;

  &:hover,
  &:focus-visible {
    background: #eff8ff;
    border-color: #b2ddff;
    outline: none;
  }

  .hint-tip-icon {
    flex: none;
    font-size: 13px;
    color: #175cd3;
  }
}

.hint-tip-wrap.tone-warning .hint-tip {
  background: #fffaeb;
  border-color: #fedf89;

  .hint-tip-icon {
    color: #dc6803;
  }

  &:hover,
  &:focus-visible {
    background: #fef0c7;
    border-color: #fec84b;
  }
}

.hint-tip-wrap.tone-muted .hint-tip {
  .hint-tip-icon {
    color: #667085;
  }

  &:hover,
  &:focus-visible {
    background: #f2f4f7;
    border-color: #d0d5dd;
  }
}
</style>

<style lang="scss">
.hint-tip-popper.el-popover.el-popper {
  max-width: calc(100vw - 24px);
  padding: 12px 14px;
  border-color: #e4e7ec;
  border-radius: 10px;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.14);

  .hint-tip-title {
    margin-bottom: 4px;
    font-size: 12.5px;
    font-weight: 600;
    line-height: 1.5;
    color: #101828;
  }

  .hint-tip-body {
    font-size: 12px;
    line-height: 1.65;
    color: #475467;

    code {
      padding: 1px 4px;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 11px;
      color: #344054;
      background: #f2f4f7;
      border-radius: 4px;
    }

    ul {
      padding-left: 16px;
      margin: 4px 0 0;
    }

    li + li {
      margin-top: 4px;
    }
  }
}
</style>
