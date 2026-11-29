function run_yale36_original_only(cbwr)
% Capture genuine original Yale results as binary64 words for six public
% synthetic scenarios and six unchanged original model entry points.
% Capture the actual launcher and MATLAB entry environments before any Yale calls.
% Startup-route evidence comes first, before every other check (D3 review).
% Count exact argument tokens from the actual MATLAB process, not the
% workflow's requested options. Do not persist the raw command line.
% Acquisition failures do not assert here: they become the census verdict
% cmdline=UNREADABLE|MALFORMED|NO_EXECUTABLE, which is written before the
% run stops. The only check that can precede the census is opening the
% census file itself (the workflow creates out/ before MATLAB starts).
root = fileparts(mfilename('fullpath'));
cmdline_status = 'OK';
argv = {};
fid = fopen('/proc/self/cmdline','rb');
if fid < 0
    cmdline_status = 'UNREADABLE';
else
    cmdline = fread(fid,Inf,'*uint8').';
    fclose(fid);
    if isempty(cmdline) || cmdline(end) ~= 0
        cmdline_status = 'MALFORMED';
    else
        argv = strsplit(char(cmdline(1:end-1)),char(0),'CollapseDelimiters',false);
        if isempty(argv{1}); cmdline_status = 'NO_EXECUTABLE'; end
        argv = argv(2:end);
    end
end
census_flags = {'-singleCompThread','-batch','-r','-nodesktop','-nosplash','-noAppIcon', ...
    '-nojvm','-nodisplay','-logfile','-sd','-useStartupFolderPref','-softwareopengl'};
census_counts = zeros(1,numel(census_flags));
for j = 1:numel(census_flags)
    census_counts(j) = sum(strcmp(argv,census_flags{j}));
end
other_count = numel(argv) - sum(census_counts);
single_count = census_counts(1);
batch_count = census_counts(2);
r_count = census_counts(3);
% The token after -batch must have the pinned helper's form; only the
% pattern verdict is kept, never the token (it holds a random temp name).
helper_command = ['^setenv\(''MW_ORIG_WORKING_FOLDER'',cd\(''/tmp/run_matlab_command-[A-Za-z0-9]{6}''\)\); ', ...
    'command_[0-9a-f]{8}_[0-9a-f]{4}_[0-9a-f]{4}_[0-9a-f]{4}_[0-9a-f]{12}$'];
batch_at = find(strcmp(argv,'-batch'));
batch_command = 'ABSENT';
if numel(batch_at) > 1
    batch_command = 'AMBIGUOUS';
elseif isscalar(batch_at) && batch_at < numel(argv)
    batch_command = 'MISMATCH';
    if ~isempty(regexp(argv{batch_at+1},helper_command,'once')); batch_command = 'MATCH'; end
end
fid = fopen(fullfile(root,'out','argv_census.tsv'),'w');
assert(fid >= 0, 'Cannot record MATLAB argv census');
fprintf(fid,'cmdline\t%s\n',cmdline_status);
if ~strcmp(cmdline_status,'OK'); fclose(fid); end
assert(strcmp(cmdline_status,'OK'), 'MATLAB process command line %s', cmdline_status);
fprintf(fid,'argc\t%d\n',numel(argv)+1);
for j = 1:numel(census_flags)
    fprintf(fid,'flag\t%s\t%d\n',census_flags{j},census_counts(j));
end
fprintf(fid,'other\t%d\n',other_count);
fprintf(fid,'batch_command\t%s\n',batch_command);
fclose(fid);
assert(any(strcmp(cbwr,{'COMPATIBLE','DEFAULT'})), 'Unknown MKL compatibility mode');
expected_cbwr = cbwr;
if strcmp(cbwr,'DEFAULT'); expected_cbwr = ''; end
% Effective branch from the pinned oneMKL mkl_types.h: MKL_CBWR_COMPATIBLE=3,
% and MKL_CBWR_BRANCH_OFF=1 when MKL_CBWR is unset. MKL_CBWR_Get(MKL_CBWR_ALL)
% must equal the same value, so a STRICT bit or AUTO fails.
expected_branch = 3;
if strcmp(cbwr,'DEFAULT'); expected_branch = 1; end
keys = {'MKL_NUM_THREADS','OMP_NUM_THREADS','MKL_CBWR'};
expected = {'1','1',expected_cbwr};
% Linux procfs exposes the initial process environment, while getenv reads
% the current environment. Preserve only the three numerical controls.
fid = fopen('/proc/self/environ','rb');
assert(fid >= 0, 'Initial process environment unavailable');
initial = char(fread(fid,Inf,'*uint8').');
fclose(fid);
entries = strsplit(initial,char(0));
launch = cell(1,numel(keys));
current = cell(1,numel(keys));
for j = 1:numel(keys)
    prefix = [keys{j},'='];
    matches = entries(startsWith(entries,prefix));
    assert(numel(matches) <= 1, 'Duplicate initial environment variable');
    launch{j} = '';
    if ~isempty(matches); launch{j} = matches{1}(numel(prefix)+1:end); end
    current{j} = getenv(keys{j});
end
threads = maxNumCompThreads;
fid = fopen(fullfile(root,'out','original_cpu.txt'),'a');
assert(fid >= 0, 'Cannot record MATLAB entry environment');
for j = 1:numel(keys)
    fprintf(fid,'MATLAB initial %s=%s\n',keys{j},launch{j});
    fprintf(fid,'MATLAB current %s=%s\n',keys{j},current{j});
end
fprintf(fid,'MATLAB entry maxNumCompThreads=%d\n',threads);
fprintf(fid,'MATLAB entry argv -singleCompThread count=%d\n',single_count);
fprintf(fid,'MATLAB entry argv -batch count=%d\n',batch_count);
fprintf(fid,'MATLAB entry argv -r count=%d\n',r_count);
fprintf(fid,'MATLAB entry argv -batch command=%s\n',batch_command);
fclose(fid);
assert(isequal(launch,expected), 'Initial MATLAB process environment mismatch');
% Owner-approved gate (29 Nov): current getenv MKL_NUM_THREADS is recorded but
% not required. The loaded MKL provider must report one thread instead, below.
assert(isequal(current(2:3),expected(2:3)), 'Current MATLAB process environment mismatch');
assert(threads == 1, 'A single computational thread is required at entry');
assert(single_count == 1, 'Exactly one -singleCompThread argument required');
assert(batch_count == 1, 'Exactly one -batch argument required');
assert(r_count == 0, 'The -r startup route is not allowed');
assert(strcmp(batch_command,'MATCH'), 'The -batch command is not the pinned helper form');
assert(exist('OCTAVE_VERSION','builtin') == 0, 'MathWorks MATLAB required');
assert(strcmp(version('-release'),'2026b'), 'MATLAB R2026b required');
assert(contains(version,'(R2026b) Update 1'), 'R2026b Update 1 required');
warning('on','all');
warning('off','backtrace');
warning('on','verbose');
stats = ver('stats');
assert(~isempty(stats), 'Statistics and Machine Learning Toolbox required');

% Read-only effective MKL query of the already loaded provider, pinned
% byte-identical probe; no setter is called and nothing is linked against MKL.
probe_dir = fullfile(tempdir,'yale36_effective_mkl_probe');
if ~exist(probe_dir,'dir'); mkdir(probe_dir); end
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','mkl_probe',fullfile(root,'mkl_probe.c'));
addpath(probe_dir);
assert(strcmp(which('mkl_probe'),fullfile(probe_dir,['mkl_probe.',mexext])), 'Unexpected MKL probe');
outdir = fullfile(root,'out');
mkl_probe(matlabroot,fullfile(outdir,'mkl_before.tsv'));
provider_before = check_effective_mkl(fullfile(outdir,'mkl_before.tsv'),expected_branch);

fixtures = fullfile(root,'..','fixtures');
upstream = fullfile(root,'upstream');
addpath(fullfile(upstream,'yale-cpm','matlab','func'));
addpath(fullfile(upstream,'yale-cpm','matlab','misc'));
addpath(fullfile(upstream,'yale-ohbm'));

required = {
    'cpm_main', fullfile(upstream,'yale-cpm','matlab','func','cpm_main.m');
    'cpm_cv', fullfile(upstream,'yale-cpm','matlab','func','cpm_cv.m');
    'ridgeCPM', fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM.m');
    'ridgeCPM_PCA', fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM_PCA.m');
    'kfold_cpm_withmatrix', fullfile(upstream,'yale-ohbm','kfold_cpm_withmatrix.m');
    'kfold_cpm_partial_withmatrix', fullfile(upstream,'yale-ohbm','kfold_cpm_partial_withmatrix.m')};
for j = 1:size(required,1)
    assert(strcmp(which(required{j,1}),required{j,2}), ...
        'Unexpected source for %s',required{j,1});
end
for name = {'corr','partialcorr','robustfit','lasso','pca','regress'}
    location = which(name{1});
    assert(startsWith(location,matlabroot) || contains(location,'built-in'), ...
        'Unexpected MathWorks implementation for %s',name{1});
end

scenarios = {'baseline','clean','severe_outlier','rescaled','reversed','47_subjects'};
profiles = {'main','ohbm','partial-pearson','partial-spearman','ridge-compat','pca'};
if ~exist(outdir,'dir'); mkdir(outdir); end

provenance = struct();
provenance.classification = 'YALE36_ORIGINAL_ONLY_MATHWORKS_R2026B_BINARY64';
provenance.release = version('-release');
provenance.runtime_version = version;
provenance.toolbox_version = stats.Version;
provenance.blas = version('-blas');
provenance.lapack = version('-lapack');
provenance.max_computation_threads = threads;
provenance.argv_single_comp_thread_count = single_count;
provenance.argv_batch_count = batch_count;
provenance.argv_r_count = r_count;
provenance.argv_argc = numel(argv)+1;
provenance.argv_batch_command = batch_command;
provenance.initial_mkl_num_threads = launch{1};
provenance.initial_omp_num_threads = launch{2};
provenance.initial_mkl_cbwr = launch{3};
provenance.mkl_cbwr = getenv('MKL_CBWR');
provenance.run_id = getenv('GITHUB_RUN_ID');
provenance.public_commit = getenv('GITHUB_SHA');
provenance.public_ref = getenv('GITHUB_REF');
provenance.run_attempt = getenv('GITHUB_RUN_ATTEMPT');
provenance.mkl_num_threads = getenv('MKL_NUM_THREADS');
provenance.effective_mkl_gate = 'loaded_provider_before_after_v1';
provenance.expected_mkl_cbwr_branch = expected_branch;
provenance.omp_num_threads = getenv('OMP_NUM_THREADS');
provenance.rng_algorithm = 'twister';
provenance.fold_policy = 'loo_sorted_training_subject_order_output';
provenance.warning_policy = 'all_on_verbose_no_backtrace_toc_filtered';
provenance.source_yale_cpm = getenv('YALE_CPM_COMMIT');
provenance.source_yale_ohbm = getenv('YALE_OHBM_COMMIT');
provenance.seed_per_profile = 665;
provenance.scenarios = scenarios;
provenance.profiles = profiles;
provenance.expected_case_count = numel(scenarios)*numel(profiles);
write_json(fullfile(outdir,'provenance.json'),provenance);

total = 0;
for si = 1:numel(scenarios)
    scenario = scenarios{si};
    inputdir = fullfile(fixtures,scenario);
    load(fullfile(inputdir,'cohort.mat'),'all_mats','all_behav');
    load(fullfile(inputdir,'covariates.mat'),'all_covar');
    load(fullfile(inputdir,'pca-targets.mat'),'multi_behav');
    N = size(all_mats,3);
    expected_N = 48;
    if strcmp(scenario,'47_subjects'); expected_N = 47; end
    assert(N == expected_N, 'Unexpected subject count for %s',scenario);
    assert(isequal(size(all_mats,1),8) && isequal(size(all_mats,2),8));
    assert(size(all_behav,1)==N && size(all_covar,1)==N && size(multi_behav,1)==N);

    for pi = 1:numel(profiles)
        profile = profiles{pi};
        primary = capture_profile(profile,all_mats,all_behav,all_covar,multi_behav,N);
        repeated = capture_profile(profile,all_mats,all_behav,all_covar,multi_behav,N);
        assert(isequal(primary,repeated), ...
            'Original repeated evidence differs for %s/%s',scenario,profile);

        evidence = struct('scenario',scenario,'profile',profile,'subjects',N, ...
            'shapes',primary.shapes,'fields',primary.fields,'word_count',primary.word_count, ...
            'rng',primary.rng,'warnings',primary.warnings);
        write_json(fullfile(outdir,sprintf('original-%s-%s.json',scenario,profile)),evidence);
        evidence.shapes = repeated.shapes;
        evidence.fields = repeated.fields;
        evidence.word_count = repeated.word_count;
        evidence.rng = repeated.rng;
        evidence.warnings = repeated.warnings;
        write_json(fullfile(outdir,sprintf('repeat-%s-%s.json',scenario,profile)),evidence);
        total = total + 1;
        fprintf('%d/%d original Yale %s %s: %d binary64 words, repetitions identical\n', ...
            total,provenance.expected_case_count,scenario,profile,evidence.word_count);
    end
end
assert(total == 36, 'Original 36-case run is incomplete');
mkl_probe(matlabroot,fullfile(outdir,'mkl_after.tsv'));
provider_after = check_effective_mkl(fullfile(outdir,'mkl_after.tsv'),expected_branch);
assert(strcmp(provider_before,provider_after), 'Effective MKL provider changed');
provenance.completed_case_count = total;
write_json(fullfile(outdir,'provenance.json'),provenance);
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

function provider = check_effective_mkl(path,expected_branch)
% Fail closed unless one mapped provider reports one thread and the expected
% branch, strictly between same-provider checks. Lowercase or Fortran-only
% exports never satisfy the exact case-sensitive names.
required = {'MKL_Get_Max_Threads','1'; 'MKL_Domain_Get_Max_Threads:BLAS','1'; ...
    'MKL_Domain_Get_Max_Threads:LAPACK','1'; ...
    'MKL_CBWR_Get:BRANCH',sprintf('%d',expected_branch); ...
    'MKL_CBWR_Get:ALL',sprintf('%d',expected_branch)};
text = fileread(path);
assert(~isempty(text) && text(end)==newline, 'Malformed effective MKL evidence');
lines = strsplit(text(1:end-1),newline,'CollapseDelimiters',false);
pre = []; post = []; seen = zeros(1,size(required,1)); providers = {};
for k = 1:numel(lines)
    row = strsplit(lines{k},char(9),'CollapseDelimiters',false);
    switch row{1}
        case 'query_unavailable'
            error('Effective MKL query unavailable');
        case 'provider_precheck'
            assert(isequal(row,{'provider_precheck','same_mapped_provider'}) && isempty(pre), ...
                'Unqualified effective MKL provider precheck');
            pre = k;
        case 'provider_postcheck'
            assert(isequal(row,{'provider_postcheck','same_mapped_provider'}) && isempty(post), ...
                'Unqualified effective MKL provider postcheck');
            post = k;
        case 'query'
            assert(numel(row)==4, 'Malformed effective MKL query');
            j = find(strcmp(required(:,1),row{2}));
            if ~isempty(j)
                assert(~seen(j) && ~isempty(pre) && isempty(post), 'Effective MKL query outside checks');
                assert(strcmp(row{3},required{j,2}), 'Effective MKL %s=%s',row{2},row{3});
                seen(j) = k;
            end
            providers{end+1} = row{4}; %#ok<AGROW>
    end
end
assert(all(seen) && ~isempty(post), 'Missing effective MKL query or provider check');
assert(numel(unique(providers))==1, 'Mixed effective MKL providers');
provider = providers{1};
end

function write_json(path,record)
fid = fopen(path,'w');
assert(fid > 0, 'Cannot write original-only evidence');
cleaner = onCleanup(@() fclose(fid));
fprintf(fid,'%s\n',jsonencode(record));
end
