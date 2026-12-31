<template>
  <div ref="host" class="code-editor" :style="{ height }" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { EditorView, basicSetup } from 'codemirror'
import { Compartment, EditorState, Prec } from '@codemirror/state'
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from '@codemirror/language'
import { nginx } from '@codemirror/legacy-modes/mode/nginx'
import { tags as t } from '@lezer/highlight'
import { useThemeStore } from '@/stores/theme'

const props = withDefaults(
  defineProps<{
    modelValue: string
    readonly?: boolean
    height?: string
  }>(),
  { readonly: false, height: '460px' }
)

const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()

const host = ref<HTMLElement>()
let view: EditorView | undefined
/** 外部同步内容时抑制 update 事件，避免把加载/切文件误判成用户编辑 */
let syncingExternal = false

const readonlyCompartment = new Compartment()
const themeCompartment = new Compartment()
const theme = useThemeStore()

function readonlyExtensions(flag: boolean) {
  return [
    EditorState.readOnly.of(flag),
    EditorView.contentAttributes.of({
      'aria-label': flag ? 'nginx 配置内容（只读）' : 'nginx 配置内容',
      spellcheck: 'false'
    })
  ]
}

const baseTheme = {
  '&': { fontSize: '12px', height: '100%' },
  // 用整数行高，避免 1.65 这类小数行高在多行内容里累积舍入误差，导致选区高亮逐渐偏移
  '.cm-scroller': { fontFamily: 'ui-monospace, Consolas, monospace', lineHeight: '20px' },
  '.cm-gutters': { backgroundColor: 'transparent', border: 'none', color: 'var(--app-text-3)' },
  '.cm-activeLineGutter': { backgroundColor: 'transparent', color: 'var(--app-text-2)' },
  '.cm-activeLine': { backgroundColor: 'var(--app-subtle)' },
  '.cm-content': { caretColor: 'var(--primary)' },
  '.cm-cursor': { borderLeftColor: 'var(--primary)' },
  '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': {
    // 用不透明色：浏览器原生选区会绘制多个重叠矩形，半透明色叠加会出现深浅色差
    backgroundColor: 'var(--editor-selection-bg, #e7e9fd)'
  }
}

const lightTheme = EditorView.theme(baseTheme)

/** 深色模式：低对比语法配色，避免纯白高亮刺眼 */
const darkHighlight = HighlightStyle.define([
  { tag: t.comment, color: '#7f8ea3', fontStyle: 'italic' },
  { tag: [t.keyword, t.controlKeyword, t.moduleKeyword, t.operatorKeyword, t.definitionKeyword], color: '#c4b5fd' },
  { tag: [t.string, t.special(t.string), t.regexp], color: '#8de5b8' },
  { tag: [t.number, t.integer, t.float, t.bool, t.null, t.atom], color: '#f0c17a' },
  { tag: [t.propertyName, t.attributeName, t.variableName, t.definition(t.variableName)], color: '#a8c1ff' },
  { tag: [t.typeName, t.className, t.tagName, t.namespace], color: '#e0b8ff' },
  { tag: [t.operator, t.punctuation, t.separator, t.bracket], color: '#9aa8ba' },
  { tag: [t.meta, t.processingInstruction], color: '#f0c17a' }
])

const darkTheme = [
  EditorView.theme(
    {
      ...baseTheme,
      '&': { fontSize: '12px', height: '100%', color: '#dbe2ea', backgroundColor: 'transparent' },
      '.cm-gutters': { backgroundColor: 'transparent', border: 'none', color: '#77869a' },
      '.cm-activeLineGutter': { backgroundColor: 'transparent', color: '#9aa8ba' },
      '.cm-activeLine': { backgroundColor: 'rgba(148, 163, 184, 0.07)' },
      '.cm-content': { caretColor: '#8b93ff' },
      '.cm-cursor': { borderLeftColor: '#8b93ff' },
      '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': {
        backgroundColor: '#33406b'
      }
    },
    { dark: true }
  ),
  Prec.highest(syntaxHighlighting(darkHighlight))
]

const gutterTheme = EditorView.theme({ '.cm-gutters': { backgroundColor: 'transparent', border: 'none' } })

function themeExtensions(mode: 'light' | 'dark') {
  return mode === 'dark' ? darkTheme : [lightTheme, gutterTheme]
}

onMounted(() => {
  if (!host.value) return

  view = new EditorView({
    state: EditorState.create({
      doc: props.modelValue ?? '',
      extensions: [
        basicSetup,
        // CodeMirror 6 没有官方 nginx 语法，用 legacy-modes 里的 stream 解析器
        StreamLanguage.define(nginx),
        readonlyCompartment.of(readonlyExtensions(props.readonly)),
        EditorView.updateListener.of((update) => {
          if (update.docChanged && !syncingExternal) emit('update:modelValue', update.state.doc.toString())
        }),
        themeCompartment.of(themeExtensions(theme.mode))
      ]
    }),
    parent: host.value
  })
})

// 外部内容变化（切换文件、加载线上配置）时同步进编辑器
watch(
  () => props.modelValue,
  (value) => {
    if (!view) return
    const current = view.state.doc.toString()
    if ((value ?? '') !== current) {
      syncingExternal = true
      view.dispatch({ changes: { from: 0, to: current.length, insert: value ?? '' } })
      syncingExternal = false
    }
  }
)

// 只读/临时编辑切换时动态重配，不需要重建编辑器
watch(
  () => props.readonly,
  (flag) => {
    view?.dispatch({ effects: readonlyCompartment.reconfigure(readonlyExtensions(flag)) })
  }
)

// 浅色 / 深色切换时重配编辑器主题，不需要重建编辑器
watch(
  () => theme.mode,
  (mode) => {
    view?.dispatch({ effects: themeCompartment.reconfigure(themeExtensions(mode)) })
  }
)

onBeforeUnmount(() => {
  view?.destroy()
  view = undefined
})

defineExpose({
  /** 供父组件主动聚焦/滚动到顶 */
  scrollTop: () => view?.dispatch({ scrollIntoView: true })
})
</script>

<style scoped lang="scss">
.code-editor {
  /* 不透明的选区底色，避免原生选区的重叠矩形叠加出深浅不一的色块 */
  --editor-selection-bg: #e7e9fd;

  overflow: hidden;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: 8px;

  :deep(.cm-editor) {
    height: 100%;
  }

  :deep(.cm-editor.cm-focused) {
    outline: none;
  }

  :deep(.cm-editor.cm-focused .cm-scroller) {
    outline: 2px solid var(--primary);
    outline-offset: -2px;
    border-radius: 7px;
  }

  /*
   * CodeMirror 的 drawSelection 自己画选区，矩形高度按文字行盒计算，
   * 与 line-height 不一致时会出现高亮带间隙、和实际复制范围对不上。
   * 这里隐藏它画的选区，改用浏览器原生选区：高亮范围与复制范围完全一致。
   */
  :deep(.cm-selectionBackground) {
    background: transparent !important;
  }

  :deep(.cm-content .cm-line::selection),
  :deep(.cm-content .cm-line) ::selection {
    background-color: var(--editor-selection-bg) !important;
  }
}
</style>
