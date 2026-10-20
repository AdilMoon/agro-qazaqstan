import {api,ApiError,setWorkspace} from './api';
import type {User} from './api';
import type {Workspace} from './farmTypes';

function key(userId:string){return 'agro-workspace:'+userId}
export function rememberWorkspace(user:User){
  try{localStorage.setItem(key(user.id),user.workspace_id)}catch{/* Storage may be disabled. */}
}
export async function restoreWorkspace(user:User,workspaces:Workspace[]):Promise<User>{
  let selected:string|null=null;
  try{selected=localStorage.getItem(key(user.id))}catch{/* Use the personal workspace. */}
  if(!selected||!workspaces.some(w=>w.id===selected)||selected===user.workspace_id){
    setWorkspace(user.workspace_id);rememberWorkspace(user);return user;
  }
  setWorkspace(selected);
  try{
    const session=await api<{user:User}>('/auth/me');
    if(session.user.id!==user.id)throw new Error('Session changed; reload the page');
    rememberWorkspace(session.user);return session.user;
  }catch(error){
    setWorkspace(user.workspace_id);
    if(error instanceof ApiError&&[403,404].includes(error.status)){rememberWorkspace(user);return user}
    throw error;
  }
}
