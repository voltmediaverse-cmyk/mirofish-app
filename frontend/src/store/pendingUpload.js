/**
 * 临时存储待上传的文件和需求
 * 用于首页点击启动引擎后立即跳转，在Process页面再进行API调用
 */
import { reactive } from 'vue'

const state = reactive({
  files: [],
  simulationRequirement: '',
  isPending: false,
  fastMode: false
})

export function setPendingUpload(files, requirement, fastMode = false) {
  state.files = files
  state.simulationRequirement = requirement
  state.isPending = true
  state.fastMode = !!fastMode
}

export function getPendingUpload() {
  return {
    files: state.files,
    simulationRequirement: state.simulationRequirement,
    isPending: state.isPending,
    fastMode: state.fastMode
  }
}

export function clearPendingUpload() {
  state.files = []
  state.simulationRequirement = ''
  state.isPending = false
  state.fastMode = false
}

export default state
