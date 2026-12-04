/* Pseudocode derived from the experiment that the builder will export. */
(() => {
 'use strict';
 const titles={
  guided_decimation:'BPGD', relay:'Relay-BP', beam:'Beam search',
  syndrome_flip:'BP-SF', impulse:'Impulse decoding', freezing:'Freezing',
  sign_flip:'Sign flipping', restart_belief:'Restart Belief', mbbp:'Multiple-bases BP'
 };
 const interventions={
  syndrome_flip:'Choose syndrome-flip candidates, decode the transformed syndrome, and lift each correction.',
  impulse:'Apply the configured impulse realization and run its decoding attempt.',
  freezing:'Temporarily freeze selected variables, run the reduced attempt, and lift its correction.',
  sign_flip:'Flip the selected posterior signs and continue the decoding attempt.',
  restart_belief:'Create the configured restart branches and decode their residual problems.'
 };
 const labels={
  'build-damping':'damping d', 'build-alpha':'min-sum scale α',
  'build-beta':'min-sum offset β', 'build-iterations':'iteration budget',
  'build-memory-affine_prior':'uniform posterior memory',
  'build-memory-posterior_momentum':'posterior momentum',
  'build-memory-affine_prior-alpha':'uniform posterior memory α',
  'build-memory-posterior_momentum-alpha':'momentum α',
  'build-memory-posterior_momentum-gamma':'momentum γ',
  'build-mbp4-alpha':'MBP4 α', 'build-mixed-affine':'affine rows',
  'build-mixed-weight':'affine row weight', 'build-mixed-checks':'redundant checks',
  'build-per-round':'BP iterations per round', 'build-rounds':'maximum decimation rounds',
  'build-epsilon':'Pauli prior weight ε', 'build-controller-options':'controller parameters',
  'build-format':'message resolution', 'build-scale':'fixed-point scale',
  'build-scope':'rounding scope', 'build-coefficients':'coefficient precision'
 };
 const scheduleLabels={
  qbp_flooding:'flooding', check_node_serial:'check-node serial',
  variable_node_serial:'variable-node serial', qbp_variable_serial:'variable-node serial',
  group_shuffled:'group-shuffled'
 };
 const hardDecisionLabels={
  strict_pauli:'strict Pauli comparisons', min_llr:'minimum Pauli LLR'
 };
 const value=x=>x == null ? 'not set' : typeof x==='number' ? String(Number(x.toPrecision(8))) : String(x);
 const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;};

 let hoveredControl = '';
 function highlight(id) {
  const root=document.getElementById('algorithm-content');
  if(!root)return;
  let found=false;
  root.querySelectorAll('[data-controls]').forEach(line=>{
   const active=Boolean(id)&&line.dataset.controls.split(' ').includes(id);
   line.classList.toggle('is-highlighted',active);
   found ||= active;
  });
  const control=document.getElementById(id || '');
  const label=labels[id] || control?.closest('label')?.firstChild?.textContent.trim() || 'this setting';
  const inactive=control?.value==='off' && (id.startsWith('build-memory-') || id.startsWith('build-controller-'));
  const message=found ? `Editing ${label} — related step highlighted.` : inactive ? `${label} is off; enable it to add its algorithm step.` : '';
  const status=document.getElementById('algorithm-highlight');
  if(status && status.textContent!==message)status.textContent=message;
 }

 function render(spec, error) {
  const root=document.getElementById('algorithm-content');
  if(!root)return;
  clearLinkedControls();
  root.replaceChildren();
  if(!spec || !spec.decoder){
   root.append(el('p',error || 'Complete the decoder configuration to see its algorithm.','small'));
   highlight();return;
  }
  const d=spec.decoder, shared=d.shared_policy || {}, controller=shared.controller || 'single';
  const mixed=d.family==='circuit_mixed_dem_bp', joint=d.family==='bp4', circuit=spec.problem?.kind==='circuit';
  const bindings=shared.memory?.bindings || [];
  if(bindings.some(binding=>!['affine_prior','posterior_momentum','v2c_damping'].includes(binding.kind))){
   root.append(el('p','Algorithm preview is unavailable for this historical memory policy. The complete specification remains available below.','small'));
   highlight();return;
  }
  const prior=bindings.filter(b=>b.kind==='affine_prior');
  const posterior=bindings.filter(b=>b.kind==='posterior_momentum');
  const dampingBinding=bindings.find(b=>b.kind==='v2c_damping');
  const policy=d.policy || shared.flooding_policy || {};
  const controls=d.mixed_controls || {};
  const damping=controls.damping ?? policy.damping ?? (dampingBinding ? 1-dampingBinding.parameters.gamma : shared.damping_gamma == null ? 0 : 1-shared.damping_gamma);
  const schedule=shared.schedule || (d.implementation==='qbp_variable_serial'?'variable_node_serial':d.mbp4?.schedule) || d.schedule || 'flooding';
  const cap=d.max_iterations ?? spec.budgets?.max_iterations;
  const name=d.implementation==='prior_tilt'?'PriorTilt':d.implementation==='mbp4'?'MBP4':
   d.variant==='qbpgd'?'Q-BPGD':controller!=='single'?(titles[controller] || controller):
   d.asced?'Grouped DEM aSCED':mixed?'Grouped DEM BP':joint?'Q-BP (joint Pauli)':circuit?'Binary DEM BP':'Binary CSS BP';
  const lines=[];
  const add=(text,depth=0,ids=[])=>lines.push({text,depth,ids});
  const budget=['build-iterations'], controllerOptions=['build-controller-options', `build-controller-${d.implementation==='prior_tilt'?'prior_tilt':controller}`];
  add(`Input: ${circuit?'detector outcomes and fault priors':'syndrome and channel priors'}`);
  add('Output: candidate correction and convergence status');

  if(d.asced){
   add('If the original detector syndrome is zero, return the identity correction.');
   add(`Construct the overcomplete graph with ${value(d.asced.extra_checks)} redundant checks and ${value(d.asced.affine_rows)} affine row(s) of weight ${value(d.asced.row_weight)}.`,0,['build-mixed-method','build-mixed-checks','build-mixed-affine','build-mixed-weight']);
   add(`Divide the total budget of ${value(cap)} BP iterations across the ${2**d.asced.affine_rows} affine assignments.`,0,['build-mixed-method','build-mixed-affine',...budget]);
   add('Run GroupedBP once per assignment with its share of the budget.',0,['build-mixed-method','build-mixed-affine']);
   add('Among converged paths, select the candidate with minimum joint prior cost; if none converged, use assignment zero.');
   add('Check the selected candidate against the original detectors and return it.');
  } else if(d.implementation==='prior_tilt'){
   const p=d.prior_tilt;
   add(`Run up to ${value(p.initial)} initial min-sum BP iterations. Return on a syndrome match.`,0,controllerOptions);
   add(`For each of up to ${value(p.rounds)} tilt rounds:`,0,controllerOptions);
   add('Use the preceding round’s posterior LLR sums and message extrema to sample prior offsets.',1,controllerOptions);
   add(`Keep the offsets fixed and continue min-sum BP for up to ${value(p.round_len)} iterations. Return on a syndrome match.`,1,controllerOptions);
   add('Return the final candidate.');
  } else if(d.variant==='qbpgd' || controller==='guided_decimation'){
   const p=d.variant==='qbpgd'?d.qbpgd:shared.options || {};
   const perRound=['build-variant','build-per-round',...budget];
   add(`For each of up to ${value(p.round_limit)} decimation rounds:`,0,['build-variant','build-rounds']);
   if(joint){
    add(`Run ${value(p.iterations_per_round)} Q-BP iterations with the current priors and messages.`,1,perRound);
    add('At the end of the round, return the candidate if it matches the original syndrome.',1);
    add('Choose the undecimated qubit and Pauli with the highest posterior probability.',1,['build-variant']);
    add(`Give that Pauli prior weight 1 − ε and each other Pauli weight ε. Normalize by 1 + 2ε (ε = ${value(p.epsilon)}).`,1,['build-variant','build-epsilon']);
   }else{
    add(`For up to ${value(p.sweeps_per_round)} BP iterations:`,1,perRound);
    add(`Update the messages using V2C damping d = ${value(damping)}.`,2,['build-damping']);
    add('Return if the candidate matches the original syndrome.',2);
    add(`Select the undecimated variable with the largest |Lᵥ| and bias its prior LLR to ±${value(p.finite_bias_magnitude)} using the sign of Lᵥ.`,1,['build-variant']);
   }
   add('After the final fixation, return the last candidate.');
  } else if(controller==='relay'){
   add(`For each of the ${value(shared.options?.legs?.length)} declared relay legs, apply its prior and memory settings and run BP.`,0,controllerOptions);
   add('Transfer the declared posterior state to the next leg; stop when the solution limit is reached.',1,controllerOptions);
   add('Return the selected candidate and check it against the original problem.');
  } else if(controller==='beam'){
   add('Run the initial BP attempt; stop if it finds an accepted candidate.',0,controllerOptions);
   add('Expand the admitted branches, run their BP continuations, and retain the configured beam.',0,controllerOptions);
   add('Repeat within the declared round and work budgets, then return the selected candidate.',0,controllerOptions);
  } else if(controller==='mbbp'){
   add(`For each of the ${value(shared.options?.bases?.length)} declared matrix representations, run its BP member with its own budget.`,0,controllerOptions);
   add('Combine the declared member ballots using the configured selection or vote, then check the original syndrome.',0,controllerOptions);
  } else if(controller!=='single'){
   const settings=Object.entries(shared.options || {}).filter(([,v])=>['number','string','boolean'].includes(typeof v)).map(([key,v])=>`${key} = ${value(v)}`);
   if(settings.length)add(`Controller parameters: ${settings.join(', ')}.`,0,controllerOptions);
   add('Run the initial BP attempt and return if its candidate is accepted.',0,controllerOptions);
   if(shared.damping_gamma!=null)add(`During BP attempts, mix fresh and old V2C messages with damping d = ${value(damping)}.`,1,['build-damping']);
   add('For each intervention admitted by the configured budget:',0,controllerOptions);
   add(interventions[controller] || `Run the ${titles[controller] || controller} intervention.`,1,controllerOptions);
   add('Apply its configured stopping and candidate-selection rules; check the returned candidate against the original syndrome.',0,controllerOptions);
  }

  const core=d.asced || (controller==='single' && d.implementation!=='prior_tilt' && d.variant!=='qbpgd');
  if(core){
   if(d.asced)add('Procedure GroupedBP(target, path budget):');
   else {
    add(mixed?'If the detector syndrome is zero, return the identity correction.':'Initialize beliefs from the priors; return an initial candidate if the configured shortcut admits it.');
   }
   const base=d.asced?1:0;
   const scheduled=scheduleLabels[schedule] || schedule.replaceAll('_',' ');
   add(`For each ${scheduled} BP iteration, up to ${d.asced?'the path budget':value(cap)}:`,base,[...budget,'build-schedule']);
   const inner=base+1;
   for(const binding of prior)add(`Uniform posterior memory: Mix channel prior and previous posterior, prior ← (1 − α)·channel + α·previous posterior (α = ${value(binding.parameters.alpha)}).`,inner,['build-memory-affine_prior','build-memory-affine_prior-alpha']);
   if(schedule!=='flooding'&&schedule!=='qbp_flooding'){
    add(d.implementation==='mbp4'?`Update checks and variables in the selected MBP4 schedule (α = ${value(d.mbp4.alpha)}).`:'Update checks and affected variables in the selected schedule order.',inner,['build-schedule','build-partitions','build-randomized','build-mbp4-alpha','build-mbp4-schedule','build-controller-mbp4']);
   } else {
    const rule=d.rule==='min_sum'||policy.check_rule==='min_sum'||['min_sum','normalized_min_sum','offset_min_sum'].includes(shared.rule) ? 'min-sum' : 'sum-product';
    const a=controls.alpha ?? policy.alpha ?? (shared.rule==='normalized_min_sum'?shared.parameter?.value:1);
    const beta=controls.beta ?? policy.beta ?? (shared.rule==='offset_min_sum'?shared.parameter?.value:0);
    add(rule==='min-sum' ? `Update check-to-variable messages with min-sum, magnitude ← ${mixed?'max(0, α·min − β)':'α·max(0, min − β)'} (α = ${value(a)}, β = ${value(beta)}).` : 'Update check-to-variable LLRs m(c → v) by sum-product.',inner,['build-rule','build-alpha','build-beta']);
    if(policy.resolution && policy.resolution.format!=='float64')add(`Round check messages at the configured ${value(policy.resolution.scope)} boundaries (${value(policy.resolution.format)}).`,inner,['build-format','build-scale','build-scope','build-coefficients']);
    add(mixed?'Combine categorical fault-group priors and check messages into state beliefs.':d.implementation==='mbp4'?`Add the anticommuting check-message sum divided by MBP4 α = ${value(d.mbp4.alpha)} to each Pauli prior LLR.`:joint?'Add the anticommuting check-message sum to each Pauli prior LLR.':'Compute posterior LLRs Lᵥ by adding the incoming check messages to the prior LLR λᵥ.',inner,d.implementation==='mbp4'?['build-controller-mbp4','build-mbp4-alpha']:[]);
   }
   for(const binding of posterior)add(`Apply posterior momentum: velocity ← γ·velocity + (1 − γ)·(old − fresh); belief ← old − α·velocity (α = ${value(binding.parameters.alpha)}, γ = ${value(binding.parameters.gamma)}).`,inner,['build-memory-posterior_momentum','build-memory-posterior_momentum-alpha','build-memory-posterior_momentum-gamma']);
   if(policy.resolution?.format!=='float64'&&policy.resolution?.scope==='all_state')add('Round beliefs before forming the hard decision.',inner,['build-format','build-scale','build-scope']);
   add(joint?`Form the Pauli hard decision (${hardDecisionLabels[policy.hard_decision] || 'kernel rule'}).`:'Form the hard-decision candidate.',inner,['build-hard']);
   if(mixed)add('If the candidate matches the current target checks, return it.',inner);
   add(d.implementation==='mbp4'?'Apply fixed inhibition by subtracting the unscaled destination check contribution.':d.implementation==='qbp_variable_serial'?'Update variable-to-check messages using the undamped rule.':`Apply V2C damping, m(v → c) ← (1 − d)·fresh + d·previous (d = ${value(damping)}).`,inner,['build-damping','build-mbp4-alpha']);
   const resolution=policy.resolution;
   if(resolution && resolution.format!=='float64')add(`Apply outgoing-message rounding at the configured ${value(resolution.scope)} boundaries.`,inner,['build-format','build-scale','build-scope','build-coefficients']);
   if(!mixed && d.stop_on_convergence!==false)add('If the candidate matches the original checks, return it.',inner);
   add('Return the final candidate when the iteration budget is exhausted.',base);
  }
  if(spec.problem?.kind==='circuit')add('After decoding, evaluate detector fit and logical-observable prediction for the returned candidate.');
  const title=el('p',name,'algorithm-title'),list=el('ol',null,'algorithm-steps');
  list.setAttribute('aria-label',`${name} algorithm steps`);
  for(const line of lines){
   const item=el('li');item.style.setProperty('--algorithm-depth',line.depth);
   if(line.ids.length)item.dataset.controls=line.ids.join(' ');
   item.append(el('span',line.text));list.append(item);
  }
  root.append(title,list);
  highlight(hoveredControl || document.activeElement?.id);
 }
 // Delegation also covers controls added when the selected kernel changes.
 function controlIn(label) {
  return label?.control || label?.querySelector('input, select, textarea');
 }
 function clearLinkedControls() {
  document.querySelectorAll('#builder-form .is-algorithm-linked').forEach(node=>node.classList.remove('is-algorithm-linked'));
 }
 function linkControls(line) {
  clearLinkedControls();
  for(const id of line.dataset.controls.split(' ')) {
   document.getElementById(id)?.closest('label')?.classList.add('is-algorithm-linked');
  }
 }
 // Pointer movement, rather than pointerover, avoids re-highlighting when a
 // re-render moves another control beneath a stationary pointer.
 document.addEventListener('pointermove',event=>{
  if(!(event.target instanceof Element))return;
  const line=event.target.closest('#algorithm-content li[data-controls]');
  if(line){linkControls(line);return;}
  const label=event.target.closest('#builder-form label');
  const control=controlIn(label);
  if(control?.id){hoveredControl=control.id;highlight(hoveredControl);}
 });
 document.addEventListener('pointerout',event=>{
  if(!(event.target instanceof Element))return;
  const line=event.target.closest('#algorithm-content li[data-controls]');
  if(line && !line.contains(event.relatedTarget))clearLinkedControls();
  const label=event.target.closest('#builder-form label');
  if(label && !label.contains(event.relatedTarget) && controlIn(label)?.id===hoveredControl){
   hoveredControl='';highlight(document.activeElement?.id);
  }
 });
 document.addEventListener('focusin',event=>{hoveredControl='';highlight(event.target.id);});
 document.addEventListener('focusout',()=>queueMicrotask(()=>highlight(hoveredControl || document.activeElement?.id)));
 globalThis.ResearchAlgorithm={render};
})();
