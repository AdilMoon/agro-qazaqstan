import type {Layer} from './api';

export function visibleSatelliteLayers(layers:Layer[],workspace:string):Layer[]{
  return layers.filter(layer=>Boolean(layer.metadata.scene_id)&&(layer.workspace_id===workspace||layer.access==='PUB'));
}
