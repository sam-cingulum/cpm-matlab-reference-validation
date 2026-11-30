function run_receipt(out,role)
% This MATLAB process's own record. Both runs call it last, after every case and after provenance.json, so it
% can't affect a result. It sets nothing, and loads, compiles and calls no probe. pair_gate.py judges the file.
% It records: the process (its id and start time), the release, the argv flag counts (never an argument's
% text), how many probe folders tempdir holds, whether one is on the path, and the functions and MEX files
% that are loaded or mapped. It doesn't show the effective MKL settings.
fid=fopen('/proc/self/stat','rb'); assert(fid>=0,'Process stat unavailable');
stat=strtrim(char(fread(fid,Inf,'*uint8').')); fclose(fid);
fid=fopen('/proc/self/cmdline','rb'); assert(fid>=0,'Process command line unavailable');
cmdline=fread(fid,Inf,'*uint8').'; fclose(fid);
assert(~isempty(cmdline) && cmdline(end)==0,'Process command line malformed');
argv=strsplit(char(cmdline(1:end-1)),char(0),'CollapseDelimiters',false);
argv=argv(2:end);
flags={'-singleCompThread','-batch','-r','-nodesktop','-nosplash','-noAppIcon', ...
    '-nojvm','-nodisplay','-logfile','-sd','-useStartupFolderPref','-softwareopengl'};
counts=zeros(1,numel(flags));
for j=1:numel(flags); counts(j)=sum(strcmp(argv,flags{j})); end
fid=fopen('/proc/self/maps','rb'); assert(fid>=0,'Process maps unavailable');
maps=char(fread(fid,Inf,'*uint8').'); fclose(fid);
mapped=unique(regexp(maps,'[^/\n]+\.mexa64(?=\s|$)','match'));
folders=dir(fullfile(tempdir,'*_effective_mkl_probe'));
[loaded_m,loaded_mex]=inmem;
fid=fopen(fullfile(out,'run_receipt.tsv'),'w'); assert(fid>=0,'Cannot write the run receipt');
fprintf(fid,'receipt\tv1\nrole\t%s\nstat\t%s\nrelease\t%s\ncmdline\tOK\nargc\t%d\n',role,stat,version,numel(argv)+1);
for j=1:numel(flags); fprintf(fid,'flag\t%s\t%d\n',flags{j},counts(j)); end
fprintf(fid,'other\t%d\n',numel(argv)-sum(counts));
fprintf(fid,'probe_dirs\t%d\nprobe_on_path\t%d\n',numel(folders),contains(path,'_effective_mkl_probe'));
for j=1:numel(loaded_m); fprintf(fid,'loaded_m\t%s\n',loaded_m{j}); end
for j=1:numel(loaded_mex); fprintf(fid,'loaded_mex\t%s\n',loaded_mex{j}); end
for j=1:numel(mapped); fprintf(fid,'mapped_mex\t%s\n',mapped{j}); end
fprintf(fid,'receipt_end\n');
assert(fclose(fid)==0,'Cannot write the run receipt');
end
