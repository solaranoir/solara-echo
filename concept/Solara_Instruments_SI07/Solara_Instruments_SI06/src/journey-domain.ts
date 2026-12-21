export type Budget={txPowerW:number;txFeedlineDb:number;txGainDbi:number;pathLossDb:number;rxGainDbi:number;rxFeedlineDb:number};
export type Stage={id:string;label:string;deltaDb:number|null;powerDbm:number};
export function signalJourney(b:Budget):Stage[]{
 const values=[b.txPowerW,b.txFeedlineDb,b.txGainDbi,b.pathLossDb,b.rxGainDbi,b.rxFeedlineDb];
 if(!values.every(Number.isFinite)||b.txPowerW<=0||b.txFeedlineDb<0||b.rxFeedlineDb<0)throw new RangeError('Invalid link budget');
 let power=30+10*Math.log10(b.txPowerW);
 const stages:Stage[]=[{id:'tx',label:'TX output',deltaDb:null,powerDbm:power}];
 for(const [id,label,deltaDb] of [['feed','TX feedline',-b.txFeedlineDb],['eirp','EIRP',b.txGainDbi],['path','Propagation',-b.pathLossDb],['gain','RX antenna',b.rxGainDbi],['rx','RX input',-b.rxFeedlineDb]] as const){power+=deltaDb;if(!Number.isFinite(power))throw new RangeError('Nonfinite stage');stages.push({id,label,deltaDb,powerDbm:power});}return stages;
}
export function matchesPrediction(stages:readonly Stage[],receivedPowerDbm:number,toleranceDb=1e-6):boolean{return stages.length===6&&Number.isFinite(receivedPowerDbm)&&Number.isFinite(toleranceDb)&&toleranceDb>=0&&Math.abs(stages[5].powerDbm-receivedPowerDbm)<=toleranceDb;}
export const demoBudget:Budget={txPowerW:5,txFeedlineDb:.5,txGainDbi:3,pathLossDb:89.74,rxGainDbi:6,rxFeedlineDb:.5};
