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
  return plugins.filter(p=>p.name!=="pending_reminders"||Array.isArray(context.reminders))
    .map(({name,description})=>({name,description,parameters:{type:"object",properties:{},required:[],additionalProperties:false}}));
}
export function executePortable(call,context){
  const allowed=toolsFor(context).some(t=>t.name===call.name)&&Object.keys(call.arguments??{}).length===0;
  const value=allowed?plugins.find(p=>p.name===call.name).run(context):"工具不可用";
  return {role:"toolResult",toolCallId:call.id,toolName:call.name,content:[{type:"text",text:JSON.stringify(value)}],
    isError:!allowed,timestamp:Date.now()};
}
