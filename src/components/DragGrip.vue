<template>
  <span class="drag-grip" aria-hidden="true">
    <i v-for="dot in 6" :key="dot" />
  </span>
</template>

<style scoped lang="scss">
.drag-grip {
  display: grid;
  grid-template-columns: repeat(2, 3px);
  grid-auto-rows: 3px;
  gap: 3px;
  align-content: center;
  justify-content: center;
  width: 9px;
  height: 15px;
  color: currentColor;
}

.drag-grip i {
  display: block;
  width: 3px;
  height: 3px;
  background: currentColor;
  border-radius: 50%;
}
</style>
