function run_effective_mkl()
% Diagnostic only: public synthetic BLAS workload; no frozen inputs or setters.
root=fileparts(mfilename('fullpath'));
log=fullfile(root,'out','entry.txt');
mark(log,'MATLAB function entered');
mark(log,['version=',version]);
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
snapshot(log,'entry');
fid=fopen('/proc/self/cmdline','rb'); assert(fid>=0);
args=strsplit(char(fread(fid,Inf,'*uint8').'),char(0)); fclose(fid);
mark(log,sprintf('argv -singleCompThread count=%d',sum(strcmp(args,'-singleCompThread'))));
mark(log,sprintf('argv -batch count=%d',sum(strcmp(args,'-batch'))));
mark(log,'compiling read-only MEX probe');
mex('-R2018a','-ldl','-output','mkl_probe',fullfile(root,'mkl_probe.c'));
snapshot(log,'after_mex_compile');
mkl_probe(matlabroot,fullfile(root,'out','mkl_before.tsv'));
snapshot(log,'after_query');
% Dense nonconstant operands, large enough to exercise BLAS dispatch.
a=reshape(mod(1:1024^2,97),1024,1024)/97;
b=reshape(mod(1:1024^2,89),1024,1024)/89;
mark(log,'BEGIN_SYNTHETIC_DGEMM');
c=a*b;
mark(log,sprintf('END_SYNTHETIC_DGEMM checksum=%.17g',sum(c(:))));
snapshot(log,'after_dgemm');
mkl_probe(matlabroot,fullfile(root,'out','mkl_after.tsv'));
snapshot(log,'after_final_query');
mark(log,'EFFECTIVE_MKL_DIAGNOSTIC_COMPLETE');
end

function snapshot(log,stage)
mark(log,['stage=',stage]);
mark(log,sprintf('maxNumCompThreads=%d',maxNumCompThreads));
keys={'MKL_NUM_THREADS','OMP_NUM_THREADS','MKL_CBWR','MKL_VERBOSE'};
fid=fopen('/proc/self/environ','rb'); assert(fid>=0);
parts=strsplit(char(fread(fid,Inf,'*uint8').'),char(0)); fclose(fid);
for j=1:numel(keys)
    prefix=[keys{j},'=']; found=parts(startsWith(parts,prefix));
    mark(log,sprintf('initial %s count=%d',keys{j},numel(found)));
    for k=1:numel(found)
        mark(log,['initial ',keys{j},'=',safe_value(found{k}(numel(prefix)+1:end))]);
    end
    mark(log,['MATLAB current ',keys{j},'=',safe_value(getenv(keys{j}))]);
end
end

function value=safe_value(value)
if isempty(value), value='<empty>'; return; end
if isempty(regexp(value,'^(0|1|COMPATIBLE)$','once')), value='<unexpected redacted>'; end
end

function mark(log,message)
fid=fopen(log,'a'); assert(fid>=0);
fprintf(fid,'%s\n',message); fclose(fid);
fprintf(1,'%s\n',message);
end
