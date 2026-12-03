function run_v1427()
% Fresh input holdout: only original MATLAB is executed here.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
% Owner ruling 29 Nov 2026: current MKL_NUM_THREADS is recorded only (MATLAB
% clears it); the loaded-provider probe below is the effective thread proof.
initial_mkl=getenv('MKL_NUM_THREADS'); initial_omp=getenv('OMP_NUM_THREADS');
initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
for fn={'regress','qr','mldivide'}
    assert(startsWith(which(fn{1}),matlabroot)||contains(which(fn{1}),'built-in'),'%s is shadowed',fn{1});
end
warning('off','backtrace');
warning('on','MATLAB:nearlySingularMatrix');
warning('on','MATLAB:singularMatrix');
warning('on','stats:regress:RankDefDesignMat');
root=fileparts(mfilename('fullpath'));
entry=capture_entry(root);
out=fullfile(root,'out'); if ~exist(out,'dir'); mkdir(out); end
input=fullfile(root,'input');
cases=readtable(fullfile(input,'cases.csv'),'TextType','string','VariableNamingRule','preserve');
assert(height(cases)==4794 && isequal(cases{:,'case'},(1:4794)'));
% Warm-up first, before the probe MEX is compiled or called: MATLAB maps mkl.so lazily, and the wrapper
% libraries (libmwblas, libmwlapack) fill their dispatch vectors at the first call of each entry point. The same
% workload is run again after the last probe; verify_effective.py requires the two files to be equal bytes.
effective_warmup(fullfile(out,'warmup_before.bin'));
probe_dir=fullfile(tempdir,'v1427_effective_mkl_probe'); if ~exist(probe_dir,'dir'); mkdir(probe_dir); end
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','mkl_probe',fullfile(root,'mkl_probe.c'));
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','wrapper_target',fullfile(root,'wrapper_target.c'));
addpath(probe_dir);
assert(strcmp(which('mkl_probe'),fullfile(probe_dir,['mkl_probe.',mexext])),'Unexpected MKL probe');
assert(strcmp(which('wrapper_target'),fullfile(probe_dir,['wrapper_target.',mexext])),'Unexpected wrapper-target probe');
mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));
[provider_before,dynamic_before]=check_effective_mkl(fullfile(out,'mkl_before.tsv'));
wrapper_target(matlabroot,provider_before,fullfile(out,'wrapper_before.tsv'));
for rep=1:2
    assert(maxNumCompThreads==1);
    raw=fopen(fullfile(input,'inputs.bin'),'r','ieee-le');
    files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
        fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
        fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
    assert(raw>0 && all(files>0));
    fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
    fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
    for i=1:height(cases)
        n=cases.n(i); p=cases.p(i);
        X=fread(raw,[n,p],'double=>double');
        y=fread(raw,[n,1],'single=>single');
        assert(isequal(size(X),[n,p])&&isequal(size(y),[n,1]));
        lastwarn('',''); eid=''; emsg=''; console=''; state='returned';
        try
            console=evalc('b=regress(y,X);');
        catch ME
            state='error'; eid=ME.identifier; emsg=ME.message;
        end
        [wmsg,wid]=lastwarn;
        fprintf(files(3),'%d\t%s\t%s\t%s\t%s\t%s\t%s\n',i,state,hextext(eid),hextext(emsg),hextext(wid),hextext(wmsg),hextext(console));
        if strcmp(state,'returned')
            if isa(b,'single'); fwrite(files(1),typecast(b(:),'uint32'),'uint32'); w=4;
            else; assert(isa(b,'double')); fwrite(files(1),typecast(b(:),'uint64'),'uint64'); w=8; end
            fprintf(files(2),'%d,b,%d,%d,%s,%d\n',i,size(b,1),size(b,2),class(b),w);
        end
    end
    assert(isempty(fread(raw,1,'uint8')));
    fclose(raw); for f=files; fclose(f); end
end
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
mkl_probe(matlabroot,fullfile(out,'mkl_after.tsv'));
[provider_after,dynamic_after]=check_effective_mkl(fullfile(out,'mkl_after.tsv'));
wrapper_target(matlabroot,provider_after,fullfile(out,'wrapper_after.tsv'));
effective_warmup(fullfile(out,'warmup_after.bin'));
assert(strcmp(dynamic_before,dynamic_after),'MKL dynamic flag changed');
assert(strcmp(provider_before,provider_after),'Effective MKL provider changed');
prov=struct('classification','V1427_FRESH_MIXED_REGRESS_ORIGINAL','V12','SEALED', ...
    'release',version,'blas',version('-blas'),'lapack',version('-lapack'), ...
    'mkl_cbwr',final_cbwr,'initial_mkl_cbwr',initial_cbwr, ...
    'initial_threads',initial_threads,'final_threads',final_threads, ...
    'initial_mkl_num_threads',initial_mkl,'final_mkl_num_threads',final_mkl, ...
    'initial_omp_num_threads',initial_omp,'final_omp_num_threads',final_omp, ...
    'effective_mkl_gate','pinned_provider_internal_getters_cbwr_auto_v2','expected_cbwr_effective_mode',2, ...
    'mkl_provider',provider_before,'run_id',getenv('GITHUB_RUN_ID'),'public_commit',getenv('GITHUB_SHA'), ...
    'cases',height(cases));
names=fieldnames(entry);
for j=1:numel(names); prov.(names{j})=entry.(names{j}); end
[~,cpu]=system('lscpu'); prov.lscpu=cpu;
f=fopen(fullfile(out,'provenance.json'),'w'); assert(f>0); fprintf(f,'%s\n',jsonencode(prov)); fclose(f);
run_receipt(out,'probed');
end

function h=hextext(s)
if isempty(s); h='-'; else; h=sprintf('%02x',unicode2native(char(s),'UTF-8')); end
end
