function capture_repeat(input,out,rep)
% One repetition: part B (original_<rep>.json, V1433's assembly of raw JSON bytes in case order) then part A
% (primitives_<rep>.json).
metadata=jsondecode(fileread(fullfile(input,'cases.json')));
cases=metadata.cases;
if isstruct(cases); cases=num2cell(cases); end
scratch=fullfile(out,sprintf('capture_%d',rep));
capture_direct_cv(input,scratch);
assert(numel(dir(fullfile(scratch,'*.json')))==numel(cases));
fid=fopen(fullfile(out,sprintf('original_%d.json',rep)),'w','n','UTF-8');
assert(fid>=0);
fprintf(fid,'[');
for i=1:numel(cases)
    name=fullfile(scratch,[cases{i}.id,'.json']);
    raw=fileread(name);
    if i>1; fprintf(fid,','); end
    fprintf(fid,'%s',raw);
    delete(name);
end
fprintf(fid,']\n');
assert(fclose(fid)==0);
rmdir(scratch);
probe_primitives(input,fullfile(out,sprintf('primitives_%d.json',rep)));
end
