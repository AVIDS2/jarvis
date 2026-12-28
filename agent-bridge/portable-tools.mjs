// Trusted, read-only capabilities. The broker supplies only the paired device's records.
const clock = date => new Intl.DateTimeFormat("zh-CN",{
  timeZone:"Asia/Shanghai",dateStyle:"full",timeStyle:"medium"
}).format(date);
const plugins = [
  {name:"local_time",description:"查当前北京时间和日期",run:()=>clock(Date.now())},
  {name:"pending_reminders",description:"列出当前手机未确认的提醒，时间按北京时间",
   run:({reminders})=>reminders.map(({text,due})=>({text,at:clock(due*1000)}))}
];
export function toolsFor(context){
  if(Array.isArray(context.plugins)){
    const list=[...context.plugins,{key:"progress",name:"查看最近任务的状态与真实结果"}];
    return list.map(p=>({
      name:"kernel_"+p.key,description:p.name+(p.confirm?"，创建待确认卡片，等待本人确认":""),
      parameters:{type:"object",properties:p.hint?{arg:{type:"string",description:p.hint}}:{},
        required:p.hint?["arg"]:[],additionalProperties:false}
    }));
  }
  return plugins.filter(p=>p.name!=="pending_reminders"||Array.isArray(context.reminders))
    .map(({name,description})=>({name,description,parameters:{type:"object",properties:{},required:[],additionalProperties:false}}));
}
export function executePortable(call,context){
  const allowed=!Array.isArray(context.plugins)&&toolsFor(context).some(t=>t.name===call.name)&&Object.keys(call.arguments??{}).length===0;
  const value=allowed?plugins.find(p=>p.name===call.name).run(context):"工具不可用";
  return {role:"toolResult",toolCallId:call.id,toolName:call.name,content:[{type:"text",text:JSON.stringify(value)}],
    isError:!allowed,timestamp:Date.now()};
}
