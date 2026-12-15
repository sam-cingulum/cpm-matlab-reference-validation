function n = capture_y36(input,out,rep)
% Yale36 disclosed-input reference run: the six original Yale entry points on the six public pack scenarios
% (pack_fixtures/, byte-identical to prepare_pack.py's inputs; inputs.sha256), one evidence file per case and
% repetition. capture_profile and original_profile below are run_yale36_original_only.m's, byte for byte
% (test_y36_kit.py), so each file has that driver's evidence grammar; the private verifier reads repetition 1 as
% original-<scenario>-<profile>.json and repetition 2 as repeat-<scenario>-<profile>.json.
assert(any(rep==[1 2]));
scenarios = {'baseline','clean','severe_outlier','rescaled','reversed','47_subjects'};
profiles = {'main','ohbm','partial-pearson','partial-spearman','ridge-compat','pca'};
n = 0;
for si = 1:numel(scenarios)
    scenario = scenarios{si};
    load(fullfile(input,[scenario '-cohort.mat']),'all_mats','all_behav');
    load(fullfile(input,[scenario '-covariates.mat']),'all_covar');
    load(fullfile(input,[scenario '-pca-targets.mat']),'multi_behav');
    N = size(all_mats,3);
    expected_N = 48;
    if strcmp(scenario,'47_subjects'); expected_N = 47; end
    assert(N == expected_N, 'Unexpected subject count for %s',scenario);
    assert(isequal(size(all_mats,1),8) && isequal(size(all_mats,2),8));
    assert(size(all_behav,1)==N && size(all_covar,1)==N && size(multi_behav,1)==N);
    for pi = 1:numel(profiles)
        profile = profiles{pi};
        primary = capture_profile(profile,all_mats,all_behav,all_covar,multi_behav,N);
        evidence = struct('scenario',scenario,'profile',profile,'subjects',N, ...
            'shapes',primary.shapes,'fields',primary.fields,'word_count',primary.word_count, ...
            'rng',primary.rng,'warnings',primary.warnings);
        fid = fopen(fullfile(out,sprintf('y36_%d_%s_%s.json',rep,scenario,profile)),'w');
        assert(fid > 0, 'Cannot write original evidence');
        fprintf(fid,'%s\n',jsonencode(evidence));
        assert(fclose(fid) == 0, 'Cannot write original evidence');
        n = n + 1;
        fprintf('repetition %d, %d/36 original Yale %s %s: %d binary64 words\n', ...
            rep,n,scenario,profile,evidence.word_count);
    end
end
end

function evidence = capture_profile(profile,all_mats,all_behav,all_covar,multi_behav,N)
% The pinned LOO sources use one randperm at entry for main/OHBM/partial.
% Replay it from the actual initial state, then restore the state before
% invoking the unchanged original. The actual final state must equal the
% replayed state, confirming no additional net RNG consumption.
% Ridge/PCA reset to this seed internally and visit explicit indices 1:N.
rng(665,'twister');
initial = rng;
if ismember(profile,{'main','ohbm','partial-pearson','partial-spearman'})
    visit = randperm(N);
    fold_source = 'replay_pinned_randperm';
else
    visit = 1:N;
    fold_source = 'explicit_indices';
end
expected_after = rng;
rng(initial);
lastwarn('','');
transcript = evalc('evidence = original_profile(profile,all_mats,all_behav,all_covar,multi_behav,N);');
actual_after = rng;
[warning_text,warning_id] = lastwarn;
assert(isequal(expected_after,actual_after), 'Unexpected RNG consumption in %s',profile);
% Retain deterministic diagnostic text, including all displayed warnings.
% Original ridge/PCA call toc once per fold; remove only its timing lines.
transcript = strrep(transcript,sprintf('\r\n'),sprintf('\n'));
transcript = regexprep(transcript,'(?m)^Elapsed time is [0-9.eE+-]+ seconds\. *\n','');
evidence.rng = struct('initial',initial,'expected_after',expected_after, ...
    'actual_after',actual_after,'fold_visit_order',visit,'fold_source',fold_source);
evidence.warnings = struct('last_id',warning_id,'last_text',warning_text, ...
    'present',~isempty(warning_text) || contains(transcript,'Warning:'), ...
    'transcript',transcript);
end

function out = original_profile(profile,all_mats,all_behav,all_covar,multi_behav,N)
values = struct();
switch profile
    case 'main'
        [pred,perf] = cpm_main(all_mats,all_behav,'pthresh',0.05,'kfolds',N);
        values.pearson_r = perf(1);
    case 'ohbm'
        [r,~,~,~,pred] = kfold_cpm_withmatrix(all_mats,all_behav,N,1,0.05,'Pearson');
        values.pearson_r = r(1);
    case {'partial-pearson','partial-spearman'}
        association = 'Pearson';
        if strcmp(profile,'partial-spearman'); association = 'Spearman'; end
        [r,~,~,~,pred] = kfold_cpm_partial_withmatrix( ...
            all_mats,all_behav,all_covar,N,1,0.05,association);
        values.pearson_r = r(1);
    case 'ridge-compat'
        [~,~,r,~,pred] = ridgeCPM(all_mats,all_behav,0.05,1e-9,0.1,(1:N)',665);
        values.pearson_r = r;
        values.alpha = 1e-9;
        values.lambda = 0.1;
    case 'pca'
        [~,~,r,~,pred,new_behav,pca_coeff] = ridgeCPM_PCA( ...
            all_mats,multi_behav,0.05,1e-6,0.1,(1:N)',665);
        values.pearson_r = r;
        values.alpha = 1e-6;
        values.lambda = 0.1;
        values.observed_fold_components = new_behav(:)';
        values.pca_loadings = pca_coeff;
    otherwise
        error('Unknown original Yale profile %s',profile);
end
values.predictions = pred(:)';
assert(numel(values.predictions)==N, 'Unexpected prediction count');

out = struct('shapes',struct(),'fields',struct(),'word_count',0);
names = fieldnames(values);
for fi = 1:numel(names)
    name = names{fi};
    value = values.(name);
    assert(isa(value,'double') && isreal(value), 'Expected real double for %s',name);
    words = cellstr(num2hex(value(:)));
    out.shapes.(name) = size(value);
    out.fields.(name) = words(:)';
    out.word_count = out.word_count + numel(words);
end
end
