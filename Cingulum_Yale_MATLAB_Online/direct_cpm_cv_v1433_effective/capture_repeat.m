function capture_repeat(input,out,rep)
% Preserve original raw JSON bytes; only assemble an ordered array.
metadata=jsondecode(fileread(fullfile(input,'cases.json')));
scratch=fullfile(out,sprintf('capture_%d',rep));
capture_direct_cv(input,scratch);
assert(numel(dir(fullfile(scratch,'*.json')))==numel(metadata.cases));
fid=fopen(fullfile(out,sprintf('original_%d.json',rep)),'w','n','UTF-8');
assert(fid>=0);
fprintf(fid,'[');
for i=1:numel(metadata.cases)
    name=fullfile(scratch,[metadata.cases(i).id,'.json']);
    raw=fileread(name);
    if i>1; fprintf(fid,','); end
    fprintf(fid,'%s',raw);
    delete(name);
end
fprintf(fid,']\n');
assert(fclose(fid)==0);
rmdir(scratch);
end
