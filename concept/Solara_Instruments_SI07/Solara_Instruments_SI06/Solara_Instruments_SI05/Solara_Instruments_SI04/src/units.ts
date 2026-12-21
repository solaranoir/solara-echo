export const clamp=(v:number,min:number,max:number)=>Math.max(min,Math.min(max,v));
export const wattsToDbm=(w:number)=>Number.isFinite(w)&&w>0?30+10*Math.log10(w):null;
export const format=(v:number|null,digits:number)=>v!==null&&Number.isFinite(v)?v.toFixed(digits):'Unavailable';
export const parseExact=(s:string,min:number,max:number,integer=false):number|null=>{if(!s.trim()||!/^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(s.trim()))return null;const v=Number(s);return Number.isFinite(v)&&v>=min&&v<=max&&(!integer||Number.isInteger(v))?v:null};
export const stepped=(v:number,delta:number,min:number,max:number)=>clamp(Number((v+delta).toPrecision(15)),min,max);
