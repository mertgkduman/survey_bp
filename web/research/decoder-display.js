/* Display-only decoder parameters. Original specifications/IDs remain immutable. */
(()=>{
const own=(o,k)=>o!=null&&Object.prototype.hasOwnProperty.call(o,k);
const val=(...xs)=>xs.find(x=>x!==undefined);
const number=x=>typeof x==='number'?Number(x.toPrecision(7)).toString():String(x);
const symbols={"d":'old V2C message weight',"γ":'fresh V2C message weight (γ = 1 − d)',"c":'final check-message cap; none means no extra cap',"cᵥ":'variable-to-check cap',"T":'maximum iterations per decode',"Tᵣ":'iterations per decimation round',"R":'maximum rounds',"s":'fixed-point scale; step = 1/s',"α":'min-sum multiplicative scale',"β":'min-sum offset',"p₀":'decoder noise parameter; for binary BP under matched depolarizing noise, p₀ = 2p/3',"ε":'fixation strength',"w":'beam width',"I₀":'initial BP sweeps',"I₊":'additional sweeps per intervention',"K":'intervention test cap',"γₗ":'disordered-memory lower coefficient',"γₕ":'disordered-memory upper coefficient',"N":'retained shots per point; a range means the count varies',"code":'code or circuit input',"noise":'physical noise model',"n":'number of physical qubits',"order":'decimation selection order'};
symbols['budget']='iteration cap inferred from curve alignment; not explicitly stated by the paper';
symbols['Δ']='number of affine rows';
symbols['Kₐ']='number of affine assignments';
symbols['wₐ']='affine row weight';
symbols['αₜ']='min-sum scale at sweep t; the first sweep has t = 1';
symbols['λ']='combination-sweep OSD search depth; BP and OSD work are reported separately';
symbols['U']='maximum additional branches or relay legs; all attempted work is counted';symbols['S']='target number of syndrome-valid solutions before selecting minimum prior weight';symbols['γ₀']='uniform dynamic-prior memory in the first relay leg';
symbols['H']='number of conditioned extra-bit hypotheses';symbols['Tₕ']='maximum sweeps per conditioned hypothesis; all branch work contributes to the total';symbols['d_min']='certified minimum-distance lower bound; a uniquely lighter valid correction permits skipping the other hypothesis';
symbols['schedule']='PriorTilt phase parameters vary with physical error rate; see the recorded phase schedule';
function describe(decoder,series={}){
 if(series.dataset_id?.startsWith("tinelli-"))return {label:series.label,algorithm:series.label,parameters:[]};
 const cfg=decoder?.configuration||{},arm=series.source_decoder_id||cfg.source_arm_id||'',dataset=series.dataset_id||'',effective=cfg.effective_configuration||{},candidate=cfg.effective_candidate,policy=cfg.effective_policy,request=cfg.experiment||decoder?.experiment_spec||cfg.portable_experiment;
 let algorithm='BP',rule,precision;const parameters=[];const add=(symbol,value)=>{if(value!==undefined)parameters.push({symbol,value:value===null?'none':value,text:`${symbol} = ${value===null?'none':number(value)}`});};
 const isJoint=family=>['bp4','joint_pauli_bp4','quaternary'].includes(family);
 const ruleName=x=>({sum_product:'SP',spa:'SP',direct_extrinsic_tanh_product:'SP',min_sum:'MS',offset_min_sum:'OMS',binary_spa:'SP'})[x]||x;
 let retired=null;
 if(request){
  const d=request.decoder,shared=d.shared_policy,controller=shared?.controller;
  const p=d.policy||shared?.flooding_policy;
  const controllerNames={guided_decimation:'BPGD',beam:'BeamSearch',relay:'RelayBP',syndrome_flip:'BP-SF',impulse:'Impulse BP',freezing:'Freezing BP',sign_flip:'Sign-flip BP',restart_belief:'Restart Belief',mbbp:'Multiple-bases BP'};
  algorithm=d.implementation==='prior_tilt'?'PriorTilt':d.implementation==='mbp4'?'MBP4':d.implementation==='qbp_variable_serial'?'Q-BP variable serial':controllerNames[controller]||
   (d.family==='circuit_mixed_dem_bp'?(d.asced?'Grouped DEM aSCED':'Grouped DEM BP'):d.family==='circuit_dem_bp'?'Detector BP':d.variant==='qbpgd'?'Q-BPGD':d.family==='bp4'?'Q-BP':'Binary BP');
  rule=ruleName(['prior_tilt','relay','beam','sign_flip','mbbp'].includes(d.implementation==='prior_tilt'?d.implementation:controller)?
   'min_sum':p?.check_rule||shared?.rule||d.rule);
  precision=p?.resolution?.format||(d.family==='bp4'&&d.rule==='min_sum'?'int8':'float64');
  const v1=/^(binary-spa-flooding|quaternary-bp4)-f64-v1$/.test(d.numerical_profile||'');
  if(v1&&d.family!=='circuit_dem_bp'&&d.implementation==='compiled')retired='Retired globally clipped code-capacity v1 kernel';
  const damping=shared?.memory?.bindings?.find(binding=>binding.kind==='v2c_damping');
  add('d',d.mixed_controls?.damping??p?.damping??(damping?1-damping.parameters.gamma:shared?.damping_gamma==null?
   (d.implementation==='compiled'&&d.numerical_profile?.endsWith('-v2')&&d.rule!=='min_sum'?.1:0):1-shared.damping_gamma));
  if(d.variant==='qbpgd'){add('Tᵣ',d.qbpgd.iterations_per_round);add('R',d.qbpgd.round_limit);add('ε',d.qbpgd.epsilon);}
  else if(controller==='guided_decimation'){add('Tᵣ',shared.options.sweeps_per_round);add('R',shared.options.round_limit);}
  else if(d.implementation==='prior_tilt'){add('I₀',d.prior_tilt.initial);add('Tᵣ',d.prior_tilt.round_len);add('R',d.prior_tilt.rounds);}
  else add('T',d.max_iterations??request.budgets.max_iterations);
  if(d.implementation==='mbp4')add('α',d.mbp4.alpha);
  if(p?.resolution?.scale!=null)add('s',p.resolution.scale);else if(d.family==='bp4'&&d.rule==='min_sum')add('s',16);
  if(p?.check_rule==='min_sum'){add('α',p.alpha);add('β',p.beta);}
  if(d.family==='circuit_mixed_dem_bp'&&d.rule==='min_sum'){add('α',d.mixed_controls?.alpha??1);add('β',d.mixed_controls?.beta??0);}
  if(d.asced){add('Δ',d.asced.affine_rows);add('Kₐ',2**d.asced.affine_rows);add('wₐ',d.asced.row_weight);}
  const priors=[...new Set(request.rate_points.map(p=>p.decoder_p0))];
  if(!['circuit_dem_bp','circuit_mixed_dem_bp'].includes(d.family))add('p₀',request.rate_points.every(p=>p.decoder_p0===p.physical_p)?'p':priors.length===1?priors[0]:'sweep');
 }else if(dataset==='wursthorn-asced-comparison'){
  algorithm=arm;
 }else if(series.dataset_id==='priortilt-figure-1-canonical'){
  algorithm=({priortilt:'PriorTilt',relay:'RelayBP',beam:'BeamSearch'})[cfg.method]||series.label;
  precision='float64';
  const b=cfg.budget||{};add('I₀',b.initial);
  if(cfg.method==='priortilt'){add('Tᵣ',b.round_len);add('R',b.rounds);if(cfg.phase_schedule_source)add('schedule','rate-dependent, 3 phases');}
  else if(cfg.method==='relay'){
   add('I₊',b.leg_len);add('U',b.additional_legs);
   const code=series.code_id?.match(/^priortilt-(bb144|bb70|gb102)-memory-x$/)?.[1]?.toUpperCase();
   const g=cfg.relay_gammas?.[code];if(g){add('γ₀',g[0]);add('γₗ',g[1]);add('γₕ',g[2]);}
  }else if(cfg.method==='beam'){add('I₊',b.segment);add('w',b.width);add('R',b.rounds);add('S',b.solutions);}
 }else if(effective.family==='bpgd'){algorithm='BPGD';rule=ruleName(effective.check_rule);precision=effective.message_resolution||effective.precision;add('d',effective.damping_old);add('cᵥ',effective.binary_paper_v2c_cap);add('Tᵣ',effective.controller.iterations_per_round);add('R',effective.controller.round_limit);add('p₀',effective.prior);
 }else if(effective.controller?.kind==='unicycle_extra_bit_hypotheses'){algorithm='Unicycle BP';rule=ruleName(effective.check_rule);precision=effective.message_resolution||effective.precision;add('d',effective.v2c_damping);add('c',effective.check_cap);add('T',effective.max_iterations);add('Tₕ',effective.controller.iterations_per_branch);add('H',effective.controller.branch_count);if(effective.controller.certified_pruning)add('d_min',effective.controller.minimum_distance_bounds?.[series.code_id]);add('p₀',effective.prior);
 }else if(effective.controller){algorithm='Q-BPGD';rule='SP';precision='float64';const p=effective.arm_policy;add('d',p.v2c_damping);add('c',p.check_cap);add('p₀',p.decoder_p0);add('Tᵣ',effective.controller.iterations_per_round);add('R',effective.controller.round_limit);add('ε',effective.controller.epsilon);
 }else if(effective.search){const c=effective.search;algorithm=c.method==='relay'?'RelayBP':'BeamSearch';rule=ruleName(effective.check_rule);precision=effective.message_resolution||effective.precision;add('d',c.damping);add('I₀',c.initial);add('I₊',c.per_unit);add('U',c.units);add('S',c.solutions);if(c.method==='beam'){add('w',c.width);add('R',c.rounds);}else{add('γ₀',c.first_gamma);add('γₗ',c.gamma_low);add('γₕ',c.gamma_high);}add('p₀',effective.prior);
 }else if(effective.method){algorithm=effective.method==='relay'?'RelayBP':'BeamSearch';const c=effective.common_controls;add('γ',effective.damping_gamma);add('I₀',c.initial_iterations);add('I₊',effective.profile_controls?.extra_iterations_per_unit);if(effective.method==='beam'){add('w',c.beam_width);add('R',c.beam_rounds);}else{add('γₗ',c.relay_gamma_low);add('γₕ',c.relay_gamma_high);}precision='float64';
 }else if(effective.mode){algorithm=effective.mode.startsWith('bpsf')?'BP-SF':'Binary BP';rule=ruleName(effective.update);add('γ',effective.damping_gamma);if(effective.bp_sweeps!=null)add('T',effective.bp_sweeps);else{const c=effective.bpsf_controls||{};add('I₀',c.baseline_sweeps);add('I₊',c.attempt_sweeps);add('K',c.test_cap);}precision='float64';
 }else if(effective.shared_policy){const p=effective.shared_policy,joint=arm.startsWith('qbp');algorithm=joint?'Q-BP':'Binary BP';rule=ruleName(p.check_rule);precision=p.resolution;add('d',p.damping_old);add('T',effective.maximum_iterations);if(arm==='binary_paper')add('cᵥ',p.binary_paper_v2c_cap);else if(own(p,'check_cap'))add('c',p.check_cap);else if(own(p,joint?'qbp_check_cap':'binary_v2_check_cap'))add('c',p[joint?'qbp_check_cap':'binary_v2_check_cap']);add('p₀',joint||effective.channel_binding!=='depolarizing'?'p':'2p/3');
 }else if(candidate){algorithm='Q-BP';rule='SP';precision='float64';add('d',candidate.damping);add('c',candidate.check_cap);add('T',candidate.max_iterations);add('p₀',candidate.p0);
 }else if(effective.family==='bp4'){algorithm='Q-BP';rule=ruleName(effective.check_rule);precision=effective.message_resolution||effective.precision;add('d',effective.v2c_damping);add('c',effective.check_cap);add('T',effective.max_iterations);add('p₀','p');
 }else if(['binary_css','bp'].includes(effective.family)){algorithm=effective.decoding_scope==='separate_xz'?'Binary BP (separate X/Z)':'Binary BP';rule=ruleName(effective.check_rule);precision=effective.message_resolution||effective.precision;add('d',effective.v2c_damping);add('c',effective.check_cap);add('T',effective.max_iterations);add('p₀',effective.prior??(effective.execution_backend==='lp1054-canonical-stack-v1'?'2p/3':undefined));
 }else if(effective.circuit_profile){algorithm='Detector BP';rule=ruleName(effective.check_rule);precision=effective.message_resolution||'float64';add('T',effective.max_iterations);
 }else if(policy){algorithm=isJoint(policy.family)?'Q-BP':'Binary BP';rule=ruleName(policy.check_rule);precision=policy.message_resolution||policy.messages?.format?.replace('signed_q8','int8')||policy.v2c?.dtype||'float64';if(/^(binary-spa-flooding|quaternary-bp4)-f64-v1$/.test(policy.numerical_profile||''))retired='Retired globally clipped code-capacity v1 kernel';add('d',val(policy.damping_old,typeof policy.damping==='number'?policy.damping:policy.damping?.coefficient_old,policy.v2c?.damping_coefficient_old));add('T',val(policy.max_iterations,policy.max_iterations_per_binary_decode));if(policy.messages?.scale!=null)add('s',policy.messages.scale);if(policy.min_sum){add('α',policy.min_sum.alpha);add('β',policy.min_sum.beta);}if(own(policy,'check_cap'))add('c',policy.check_cap);if(policy.profile_id?.endsWith('v2')||policy.schema==='vanilla-bp-decoder-v1')add('p₀',algorithm==='Binary BP'?'2p/3':'p');if(policy.id==='bp4_ms_both_changes_diagnostic'){precision='int8 scalar / float64 state';add('s',16);}
 }else if(dataset==='yao-non-osd-results'){
  const joint=['a5','b2'].includes(series.code_id);algorithm=arm==='qbp'?'Q-BP':arm==='bp'?'Binary BP':joint?'Q-BPGD':'BPGD';rule='SP';precision='float64';add('d',0);if(arm==='qbp'||arm==='bp')add('T',100);else{const match=arm.match(/_t(\d+)/);add('Tᵣ',match?Number(match[1]):undefined);const rounds=arm.match(/_r(\d+)/);add('R',rounds?Number(rounds[1]):'n');if(arm.includes('random'))parameters.push({symbol:'order',value:'random',text:'order = random'});}if(!joint)add('cᵥ',25);else add('c',null);add('p₀','p');
 }
 if(effective.budget_status==='curve_inferred_not_source_specified')add('budget','inferred');
 if(effective.alpha_schedule==='1-2**(-iteration)')add('αₜ',effective.alpha!=null&&effective.alpha!==1?`${effective.alpha} × (1 − 2⁻ᵗ)`:'1 − 2⁻ᵗ');
 else if(effective.check_rule==='min_sum'&&effective.alpha!=null)add('α',effective.alpha);
 if(effective.check_rule==='min_sum'&&effective.beta!=null)add('β',effective.beta);
 if(effective.postprocessing?.method==='OSD_0')algorithm=(isJoint(effective.family)?'Q-BP':'BP')+'+OSD-0';
 if(effective.postprocessing?.method==='OSD_CS'){algorithm=(isJoint(effective.family)?'Q-BP':'BP')+'+OSD-CS';add('λ',effective.postprocessing.order);}
 if(dataset==='pfister-presentation-local-pilots'&&arm.startsWith('bp4_'))retired='Retired experimental Q8 clipping of Q-BP state';
 if(dataset==='pfister-presentation-full-v2-curves'&&arm==='bp4_vanilla_ms_q8')retired='Retired experimental Q8 clipping of Q-BP state';
 let noise=request?.channel?.kind||effective.channel_binding||effective.noise_model||effective.channel?.kind||policy?.noise;
 if(!noise){if(dataset.startsWith('yao-cross-code-depolarizing')||dataset==='yao-vanilla-a5-b2'||dataset.startsWith('yao-bp4-tuning')||dataset.startsWith('yao-tuned-qbpgd')||dataset.startsWith('pfister-'))noise='depolarizing';else if(dataset==='yao-cross-code-plain-baselines'||dataset==='yao-non-osd-results')noise=['a5','b2'].includes(series.code_id)?'depolarizing':'x_only';}
 if(noise)add('noise',/x_only|x_bit_flip|X_only/.test(noise)?'X-only':/depolariz/.test(noise)?'depolarizing':noise==='embedded_circuit'?'circuit':noise);
 const parts=[algorithm,rule,...parameters.map(p=>p.text),precision?`precision = ${precision}`:null].filter(Boolean);
 return{label:parts.join(', '),parameters,algorithm,rule,precision,retired};
}
function labels(catalog){const result=new Map(),groups=new Map();for(const s of catalog.result_series){const decoder=catalog.decoders.find(d=>d.decoder_id===s.decoder_id),info=describe(decoder,s);result.set(s.series_id,{...info});if(info.retired)continue;const key=s.code_id+'\n'+info.label;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(s);}
 // Sample counts and source sets identify evidence records, not a decoder.
 // They remain in the curve projection and table instead of splitting names.
 return result;
}
function pointSchedule(point){
 const s=point?.metadata?.prior_tilt_schedule;
 if(!s||!Array.isArray(s.ends)||!Array.isArray(s.phases)||s.phases.length!==s.ends.length+1)return '';
 const phases=s.phases.map((values,i)=>{
  const from=i?s.ends[i-1]+1:1,to=s.ends[i];
  return `rounds ${from}${to==null?' onward':'–'+to}: π = ${number(values[0])}, c₁ = ${number(values[1])}, c₂ = ${number(values[2])}, θ = ${number(values[3])}`;
 });
 return `PriorTilt schedule (optimized at p = ${number(s.optimized_at)}); ${phases.join('; ')}`;
}
globalThis.DecoderDisplay={describe,labels,symbols,pointSchedule};
})();
