<template>
  <svg
    class="menu-icon"
    viewBox="0 0 24 24"
    width="16"
    height="16"
    fill="none"
    stroke="currentColor"
    stroke-width="1.7"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <template v-if="name === 'monitor'">
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8M12 16v4M7 10h2l1.2-2.5L12 12l1.3-2H17" />
    </template>

    <template v-else-if="name === 'params'">
      <path d="M4 7h16M4 12h16M4 17h16" />
      <circle cx="9" cy="7" r="2" />
      <circle cx="15" cy="12" r="2" />
      <circle cx="10" cy="17" r="2" />
    </template>

    <template v-else-if="name === 'balance'">
      <circle cx="12" cy="5" r="2.2" />
      <circle cx="5" cy="18" r="2.2" />
      <circle cx="19" cy="18" r="2.2" />
      <path d="M12 7.2v3.3M12 10.5l-6 5.3M12 10.5l6 5.3" />
    </template>

    <template v-else-if="name === 'route'">
      <rect x="3" y="5" width="10" height="14" rx="2" />
      <path d="M6.5 9h3M6.5 12h3M13 12h7M17.5 9l3 3-3 3" />
    </template>

    <template v-else-if="name === 'forward'">
      <path d="M21 3L10 14" />
      <path d="M21 3l-6.4 18-4.1-7.5L3 9.4z" />
    </template>

    <template v-else-if="name === 'layer4'">
      <path d="M12 3l8.5 4.5L12 12 3.5 7.5z" />
      <path d="M3.5 12L12 16.5 20.5 12" />
      <path d="M3.5 16.5L12 21l8.5-4.5" />
    </template>

    <template v-else-if="name === 'site'">
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M3 8.5h18M6 6.3h.01M8.5 6.3h.01M8 12h8M8 15.5h5" />
    </template>

    <template v-else-if="name === 'template'">
      <path d="M9 4c-1.8 0-2.5 1-2.5 3v2.2c0 1.5-.6 2.3-2 2.8 1.4.5 2 1.3 2 2.8V17c0 2 .7 3 2.5 3" />
      <path d="M15 4c1.8 0 2.5 1 2.5 3v2.2c0 1.5.6 2.3 2 2.8-1.4.5-2 1.3-2 2.8V17c0 2-.7 3-2.5 3" />
    </template>

    <template v-else-if="name === 'shield'">
      <path d="M12 3l7 3v5.5c0 4.3-2.9 7.4-7 9-4.1-1.6-7-4.7-7-9V6z" />
      <path d="M9 11.8l2.1 2.2L15.2 10" />
    </template>

    <template v-else-if="name === 'certificate'">
      <circle cx="12" cy="9" r="5" />
      <path d="M9.8 9l1.5 1.6 2.9-3M9 13.2l-1.3 7 4.3-2.4 4.3 2.4-1.3-7" />
    </template>

    <template v-else-if="name === 'deploy'">
      <path d="M12 15V4M8 8l4-4 4 4" />
      <path d="M4 15v4h16v-4" />
    </template>

    <template v-else-if="name === 'terminal'">
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M7 9l3 3-3 3M12 15h5" />
    </template>

    <template v-else-if="name === 'archive'">
      <rect x="3" y="7" width="18" height="13" rx="2" />
      <path d="M3 7l2.2-3h13.6L21 7M10 12h4" />
    </template>

    <template v-else-if="name === 'history'">
      <rect x="6" y="4" width="12" height="17" rx="2" />
      <rect x="9" y="2.5" width="6" height="3.5" rx="1" />
      <path d="M9 11h6M9 15h4" />
    </template>

    <template v-else>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 7.6h.01" />
    </template>
  </svg>
</template>

<script setup lang="ts">
defineProps<{ name: string }>()
</script>
