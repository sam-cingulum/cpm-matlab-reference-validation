function n=probe_v1441(kit,export,out)
% V1441 Kit A miss diagnosis: a DISCLOSED PROBE that certifies nothing (lead rulings m1a2774156e6e755,
% m1a277481fd845e8). Synthetic smoke-seed cohorts only; never the holdout; no forecast is read.
%
% For each case of this job's part (CPM_V1441_PROBE_PART), in one MATLAB process:
%  (0) the real call, as capture_v1441.m makes it: unchanged CPM_OHBM 708999b kfold_cpm_withmatrix /
%      kfold_cpm_partial_withmatrix (or, for class case 20, Yale b903f83 cpm(g,opts).run/evaluate), with the
%      printed text kept by diary (so an error keeps it too) and the case's peak RSS (clear_refs 5, then VmHWM);
%  (ii) a driver-level replay of the OHBM fold loop, statement for statement as the pinned source (withmatrix lines 13-82, partial 15-95)
%      (no upstream file is edited), recording every fold's intermediates; its pred_all must equal (0)'s word for
%      word or the replay is written NOT_FAITHFUL and only (i) stands;
%  (i) kernel isolation on the Rust export's own words (kit_a_probe, SHA256SUMS pinned by the workflow): per fold,
%      MATLAB's sum over Rust's masks, regress, qr(X,0) with E, Q'*y, the solve, mldivide, X_test*b for Rust's
%      and MATLAB's b, and geqp3's column-norm downdate tests recomputed in MATLAB (labelled MATLAB-computed).
%
% Output (out/): status.tsv (one row per case), real_words.bin + real_fields.csv, and for (ii) and (i)
% <name>_words.bin + <name>_layout.tsv (case, iter, fold, block, offset in binary64 words, count), plus
% replay.tsv, kernel.tsv and h1a_matlab.tsv. Block names in (ii) are the Rust export's: held, pos, neg (1-based),
% x_train ([sp sn 1], column-major), y_train, b, x_test ([sp sn]), pred.
part=getenv('CPM_V1441_PROBE_PART');
parts=struct('P1',[10 11 12 13 14 15 16 17 18 19 20 24 27 35],'P2',[51 56 58 64 65 67 75]);
assert(isfield(parts,part),'CPM_V1441_PROBE_PART must be P1 or P2');
want=parts.(part);
spec=jsondecode(fileread(fullfile(kit,'cases.json')));
assert(strcmp(spec.schema,'cpm-scale-v1441-cases-v1'));
cases=spec.cases; if isstruct(cases); cases=num2cell(cases); end
nums=cellfun(@(c) c.case,cases);
input=fullfile(kit,'input');
yale=fullfile(kit,'upstream','yale','matlab');
ohbm=fullfile(kit,'upstream','ohbm');
F.status=fopen(fullfile(out,'status.tsv'),'w');
F.real=fopen(fullfile(out,'real_words.bin'),'w','ieee-le'); F.realf=fopen(fullfile(out,'real_fields.csv'),'w');
F.rw=fopen(fullfile(out,'replay_words.bin'),'w','ieee-le'); F.rl=fopen(fullfile(out,'replay_layout.tsv'),'w');
F.kw=fopen(fullfile(out,'kernel_words.bin'),'w','ieee-le'); F.kl=fopen(fullfile(out,'kernel_layout.tsv'),'w');
F.replay=fopen(fullfile(out,'replay.tsv'),'w'); F.kernel=fopen(fullfile(out,'kernel.tsv'),'w');
F.h1a=fopen(fullfile(out,'h1a_matlab.tsv'),'w');
assert(all(structfun(@(f) f>0,F)));
fprintf(F.status,['case\troute\tcohort\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\tseconds\t' ...
    'vmrss_before_kib\tvmhwm_kib\treplay\tkernel_folds\tdiary_hex_on_error\n']);
fprintf(F.realf,'case,field,rows,columns,class,word_bytes\n');
fprintf(F.rl,'case\titer\tfold\tblock\toffset_words\tcount\n');
fprintf(F.kl,'case\titer\tfold\tblock\toffset_words\tcount\n');
fprintf(F.replay,'case\titer\tfold\tstatus\terror_id\tn_held\tn_pos\tn_neg\tb_hex\twarning_id\n');
fprintf(F.kernel,['case\titer\tfold\tsums_equal_rust\tregress_warning_id\tqr_E\tqr_rank\tb_regress_equal_rust\t' ...
    'b_qr_equal_regress\tb_mldivide_equal_regress\tpred_rust_b_equal_rust\tpred_matlab_b_equal_rust\n']);
fprintf(F.h1a,'case\titer\tfold\tstep\tposition\tcolumn\tvalue_hex\tfired\tlabel\n');
loaded=''; X=[]; B=[]; M=[]; n=0;
for k=want
    c=cases{find(nums==k,1)};
    if ~strcmp(loaded,c.cohort)
        X=[]; B=[]; %#ok<NASGU>
        [X,B,M]=load_cohort(input,c.cohort); loaded=c.cohort;
    end
    y=column(B,M,c.y);
    t0=tic; rss0=status_kib('VmRSS');
    clear_peak();
    dfile=fullfile(out,sprintf('diary_%03d.txt',c.case));
    lastwarn('',''); ok=true; eid=''; emsg=''; replay='-'; kfolds=0; d=''; pa=[];
    diary(dfile);
    try
        switch c.route
            case {'ohbm','partial'}
                Z=[]; if strcmp(c.route,'partial'); Z=column(B,M,c.covariates); end
                d=use(ohbm,{'kfold_cpm_withmatrix','kfold_cpm_partial_withmatrix'});
                rng(c.seed,'twister');
                if strcmp(c.route,'ohbm')
                    [ar,ap,~,~,pa]=kfold_cpm_withmatrix(X,y,c.kfolds,c.iterations,c.p,c.type);
                else
                    [ar,ap,~,~,pa]=kfold_cpm_partial_withmatrix(X,y,Z,c.kfolds,c.iterations,c.p,c.type);
                end
                rmpath(d); d='';
                put_real(F,c.case,'all_r',ar); put_real(F,c.case,'all_p',ap); put_real(F,c.case,'pred_all',pa);
            case 'class'
                % capture_v1441.m's class branch: the case must name model cpm; control only if the case has one.
                assert(isfield(c,'model') && strcmp(c.model,'cpm'),'V1441:caseModel', ...
                    'kit case %d (class) must name model cpm',c.case);
                d=use(fullfile(yale,'oop'),{'cpm','rcpm','cross','predictory','group','subject','phenotype'});
                g=buildgroup(X); control=[]; if isfield(c,'control'); control=column(B,M,c.control); end
                p=phenotype("synthetic",y);
                opts=struct('control',control,'phenotype',p,'k',c.kfolds,'thresh',c.p,'seed',c.seed);
                obj=cpm(g,opts); clear g
                rng(c.seed,'twister'); obj.run(); obj.evaluate();
                rmpath(d); d='';
                fn={'Y','coef_total','coef0_total','lambda_total','q_s','r_pearson','r_rank','mse'};
                for q=1:numel(fn); put_real(F,c.case,fn{q},obj.(fn{q})); end
                clear obj p opts control
            otherwise
                error('bad route %s',c.route);
        end
    catch e
        ok=false; eid=e.identifier; emsg=e.message;
        if ~isempty(d); rmpath(d); end
    end
    diary off
    [~,wid]=lastwarn;
    hwm=status_kib('VmHWM'); secs=toc(t0);
    dtext='-'; if ~ok; dtext=hextext(fileread(dfile)); end
    % (ii) then (i): after the real call's peak RSS is read, so they do not count in it.
    if any(strcmp(c.route,{'ohbm','partial'}))
        rp=replay_case(F,c,X,y,column_or_empty(B,M,c));
        if ok && ~isempty(rp)
            if isequal(typecast(rp(:),'uint64'),typecast(pa(:),'uint64')); replay='FAITHFUL'; else; replay='NOT_FAITHFUL'; end
        elseif ~ok && isempty(rp)
            replay='BOTH_ERROR';
        else
            replay='NOT_FAITHFUL';
        end
        kfolds=kernel_case(F,c,X,export);
    end
    n=n+1;
    state='returned'; if ~ok; state='error'; end
    fprintf(F.status,'%d\t%s\t%s\t%s\t%s\t%s\t%s\t%.3f\t%d\t%d\t%s\t%d\t%s\n',c.case,c.route,c.cohort,state, ...
        hextext(eid),hextext(emsg),hextext(wid),secs,rss0,hwm,replay,kfolds,dtext);
    fprintf('V1441 probe %s case %d (%s, %s): %s %s, %.1f s, peak %d KiB, replay %s, %d kernel folds\n',part, ...
        c.case,c.route,c.cohort,state,eid,secs,hwm,replay,kfolds);
end
f=fieldnames(F); for j=1:numel(f); assert(fclose(F.(f{j}))==0); end
end

function pa=replay_case(F,c,mat,score,covar)
% kfold_cpm_withmatrix.m lines 13-82 / kfold_cpm_partial_withmatrix.m lines 15-95 (CPM_OHBM 708999b), statement for
% statement, with the intermediates written out. Returns pred_all, or [] when a fold raised (as the real call does).
type=c.type; no_fold=c.kfolds; no_iter=c.iterations; thresh=c.p;
no_nodes=size(mat,1); no_sub=size(mat,3);
mat=reshape(mat,no_nodes*no_nodes,no_sub);
aa=ones(no_nodes,no_nodes); aa_upp=triu(aa,1); upp_id=find(aa_upp>0);
per_fold=round(no_sub/no_fold);
pred_all=zeros(no_sub,no_iter);
rng(c.seed,'twister');
for iter=1:no_iter
    cur_order=randperm(no_sub);
    pred=zeros(no_sub,1);
    for fold=1:no_fold
        cur_fold=cur_order((fold-1)*per_fold+1:min(fold*per_fold,no_sub));
        cur_no_train_sub=no_sub-length(cur_fold);
        cur_no_test_sub=length(cur_fold);
        put(F.rw,F.rl,c.case,iter,fold,'held',cur_fold);
        lastwarn('','');
        try
            train_data=mat(upp_id,:);
            train_data(:,cur_fold)=[];
            train_score=score;
            train_score(cur_fold)=[];
            test_data=mat(upp_id,cur_fold);
            if strcmp(c.route,'ohbm')
                [r_mat,p_mat]=corr(train_data',train_score,'type',type);
            else
                train_covar=covar;
                if size(covar,2)>1; train_covar(cur_fold,:)=[]; else; train_covar(cur_fold)=[]; end
                [r_mat,p_mat]=partialcorr(train_data',train_score,train_covar,'type',type);
            end
            pos_edge=find(r_mat>0&p_mat<thresh);
            neg_edge=find(r_mat<0&p_mat<thresh);
            put(F.rw,F.rl,c.case,iter,fold,'pos',pos_edge); put(F.rw,F.rl,c.case,iter,fold,'neg',neg_edge);
            train_sumpos=sum(train_data(pos_edge,:));
            train_sumneg=sum(train_data(neg_edge,:));
            test_sumpos=sum(test_data(pos_edge,:));
            test_sumneg=sum(test_data(neg_edge,:));
            Xt=[train_sumpos',train_sumneg',ones(cur_no_train_sub,1)];
            put(F.rw,F.rl,c.case,iter,fold,'x_train',Xt); put(F.rw,F.rl,c.case,iter,fold,'y_train',train_score);
            lastwarn('','');
            b=regress(train_score,Xt);
            [~,wid]=lastwarn;
            put(F.rw,F.rl,c.case,iter,fold,'b',b);
            Xs=[test_sumpos',test_sumneg',ones(cur_no_test_sub,1)];
            put(F.rw,F.rl,c.case,iter,fold,'x_test',Xs(:,1:2));
            test_estimate=Xs*b;
            put(F.rw,F.rl,c.case,iter,fold,'pred',test_estimate);
            pred(cur_fold)=test_estimate;
            fprintf(F.replay,'%d\t%d\t%d\tfit\t-\t%d\t%d\t%d\t%s\t%s\n',c.case,iter,fold,numel(cur_fold), ...
                numel(pos_edge),numel(neg_edge),hexwords(b),dash(wid));
        catch e
            fprintf(F.replay,'%d\t%d\t%d\terror\t%s\t%d\t-\t-\t-\t-\n',c.case,iter,fold,dash(e.identifier),numel(cur_fold));
            pa=[];
            return
        end
    end
    pred_all(:,iter)=pred;
end
pa=pred_all;
end

function nf=kernel_case(F,c,mat,export)
% (i): MATLAB's kernels on the Rust export's own words, fold by fold.
dir_=fullfile(export,sprintf('case_%03d',c.case));
L=readlayout(fullfile(dir_,'layout.tsv'));
fid=fopen(fullfile(dir_,'words.bin'),'r','ieee-le'); assert(fid>0);
W=fread(fid,Inf,'*double'); fclose(fid);
blk=@(it,fo,name) W(L.offset(L.iter==it & L.fold==fo & strcmp(L.block,name))+(1:L.count(L.iter==it & L.fold==fo & strcmp(L.block,name))));
has=@(it,fo,name) any(L.iter==it & L.fold==fo & strcmp(L.block,name));
no_nodes=size(mat,1); no_sub=size(mat,3);
mat=reshape(mat,no_nodes*no_nodes,no_sub);
upp_id=find(triu(ones(no_nodes,no_nodes),1)>0);
keys=unique([L.iter L.fold],'rows','stable');
nf=0;
for q=1:size(keys,1)
    it=keys(q,1); fo=keys(q,2);
    if ~has(it,fo,'b'); continue; end
    held=blk(it,fo,'held'); pe=blk(it,fo,'pos'); ne=blk(it,fo,'neg');
    Xr=reshape(blk(it,fo,'x_train'),[],3); yr=blk(it,fo,'y_train'); br=blk(it,fo,'b');
    nt=size(Xr,1);
    train=mat(upp_id,:); train(:,held)=[];
    sp=sum(train(pe,:)); sn=sum(train(ne,:)); clear train
    put(F.kw,F.kl,c.case,it,fo,'sum_pos_matlab',sp); put(F.kw,F.kl,c.case,it,fo,'sum_neg_matlab',sn);
    sums_eq=same([sp' sn'],Xr(:,1:2));
    lastwarn('','');
    bm=regress(yr,Xr);
    [~,rwid]=lastwarn;
    [Q,R,E]=qr(Xr,0);
    dR=abs(diag(R)); p=sum(dR>max(nt,3)*eps(R(1)));
    qty=Q'*yr;
    bq=zeros(3,1); if p>0; bq(E(1:p))=R(1:p,1:p)\(Q(:,1:p)'*yr); end
    lastwarn('','');
    bd=Xr\yr;
    put(F.kw,F.kl,c.case,it,fo,'b_regress',bm); put(F.kw,F.kl,c.case,it,fo,'qr_E',E(:));
    put(F.kw,F.kl,c.case,it,fo,'qr_diag_R',diag(R)); put(F.kw,F.kl,c.case,it,fo,'qr_Qty',qty);
    put(F.kw,F.kl,c.case,it,fo,'b_qr',bq); put(F.kw,F.kl,c.case,it,fo,'b_mldivide',bd);
    eq_pred_r='-'; eq_pred_m='-';
    if has(it,fo,'x_test')
        Xs=[reshape(blk(it,fo,'x_test'),[],2) ones(numel(held),1)];
        pr=Xs*br; pm=Xs*bm; rust=blk(it,fo,'pred');
        put(F.kw,F.kl,c.case,it,fo,'pred_rust_b',pr); put(F.kw,F.kl,c.case,it,fo,'pred_matlab_b',pm);
        eq_pred_r=yn(same(pr,rust)); eq_pred_m=yn(same(pm,rust));
    end
    [vals,fired,steps,pos,cols]=h1a_matlab(Xr);
    for j=1:numel(vals)
        fprintf(F.h1a,'%d\t%d\t%d\t%d\t%d\t%d\t%s\t%d\tMATLAB-computed\n',c.case,it,fo,steps(j),pos(j),cols(j), ...
            hexwords(vals(j)),fired(j));
    end
    fprintf(F.kernel,'%d\t%d\t%d\t%s\t%s\t%s\t%d\t%s\t%s\t%s\t%s\t%s\n',c.case,it,fo,yn(sums_eq),dash(rwid), ...
        sprintf('%d ',E),p,yn(same(bm,br)),yn(same(bq,bm)),yn(same(bd,bm)),eq_pred_r,eq_pred_m);
    nf=nf+1;
end
end

function [vals,fired,steps,pos,cols]=h1a_matlab(A)
% LAPACK dgeqp3/dlaqp2's column-norm downdate test, recomputed in MATLAB from the Rust design (a cross-check that
% still gives a flag where the Rust trace is VOID). Norms by norm(); reflectors as dlarfg. MATLAB-computed: its
% words need not equal the Rust mirror's.
[m,n]=size(A); tol3z=sqrt(eps/2);
vn1=zeros(1,n); for j=1:n; vn1(j)=norm(A(:,j)); end
vn2=vn1; perm=1:n; vals=[]; fired=[]; steps=[]; pos=[]; cols=[];
for i=1:min(m,n)
    [~,pv]=max(abs(vn1(i:n))); pv=pv+i-1;
    if pv~=i
        A(:,[pv i])=A(:,[i pv]); perm([pv i])=perm([i pv]); vn1(pv)=vn1(i); vn2(pv)=vn2(i);
    end
    alpha=A(i,i); x=A(i+1:m,i); xn=norm(x);
    if xn==0
        tau=0; v=[1;zeros(m-i,1)];
    else
        beta=-sign_(alpha)*norm([alpha;x]); tau=(beta-alpha)/beta; v=[1;x/(alpha-beta)]; A(i,i)=beta;
    end
    if i<n && tau~=0
        C=A(i:m,i+1:n); A(i:m,i+1:n)=C-tau*v*(v'*C);
    end
    for j=i+1:n
        if vn1(j)~=0
            % dlaqp2's own form, 1-(|a|/vn1)^2 (as the Rust mirror computes it), not (1-t)*(1+t).
            t=abs(A(i,j))/vn1(j); t=max(0,1-t^2); r=vn1(j)/vn2(j); val=t*r^2;
            vals(end+1)=val; fired(end+1)=val<=tol3z; steps(end+1)=i; pos(end+1)=j; cols(end+1)=perm(j); %#ok<AGROW>
            if val<=tol3z
                if i<m; vn1(j)=norm(A(i+1:m,j)); vn2(j)=vn1(j); else; vn1(j)=0; vn2(j)=0; end
            else
                vn1(j)=vn1(j)*sqrt(t);
            end
        end
    end
end
end

function s=sign_(a)
s=1; if a<0; s=-1; end
end

function L=readlayout(path)
t=strsplit(strtrim(fileread(path)),newline);
t=t(2:end); n=numel(t);
L.iter=zeros(n,1); L.fold=zeros(n,1); L.block=cell(n,1); L.offset=zeros(n,1); L.count=zeros(n,1);
for j=1:n
    f=strsplit(t{j},sprintf('\t'));
    L.iter(j)=str2double(f{1}); L.fold(j)=str2double(f{2}); L.block{j}=f{3};
    L.offset(j)=str2double(f{4}); L.count(j)=str2double(f{5});
end
end

function put(fw,fl,k,it,fo,name,v)
off=ftell(fw)/8;
fwrite(fw,typecast(double(v(:)),'uint64'),'uint64');
fprintf(fl,'%d\t%d\t%d\t%s\t%d\t%d\n',k,it,fo,name,off,numel(v));
end

function put_real(F,k,name,v)
assert(isnumeric(v)||islogical(v),'case %d field %s is not numeric',k,name);
fwrite(F.real,typecast(double(v(:)),'uint64'),'uint64');
fprintf(F.realf,'%d,%s,%d,%d,%s,8\n',k,name,size(v,1),size(v,2),class(v));
end

function tf=same(a,b)
tf=isequal(size(a(:)),size(b(:))) && isequal(typecast(double(a(:)),'uint64'),typecast(double(b(:)),'uint64'));
end

function s=yn(tf)
s='0'; if tf; s='1'; end
end

function clear_peak()
% Linux: writing 5 to clear_refs resets the peak RSS (VmHWM) to the current RSS.
fid=fopen('/proc/self/clear_refs','w'); assert(fid>0,'cannot open /proc/self/clear_refs');
fprintf(fid,'5'); assert(fclose(fid)==0);
end

function v=status_kib(key)
t=fileread('/proc/self/status');
tok=regexp(t,[key ':\s+(\d+) kB'],'tokens','once'); assert(~isempty(tok),'no %s',key);
v=str2double(tok{1});
end

function Z=column_or_empty(B,M,c)
Z=[]; if isfield(c,'covariates'); Z=column(B,M,c.covariates); end
end

function [A,B,m]=load_cohort(input,name)
% capture_v1441.m's load_cohort, unchanged: edges into both triangles by assignment, diagonal +0, and the
% rebuilt array's SHA-256 must equal the generator's.
m=jsondecode(fileread(fullfile(input,[name '.json'])));
assert(strcmp(m.schema,'cpm-scale-v1441-inputs-v1') && strcmp(m.cohort,name));
R=m.regions; n=m.subjects; ne=m.edges; nb=numel(m.behaviour);
assert(ne==R*(R-1)/2);
up=zeros(ne,1); lo=zeros(ne,1); e=0;
for a=1:R-1
    for b=a+1:R
        e=e+1; up(e)=a+(b-1)*R; lo(e)=b+(a-1)*R;
    end
end
fid=fopen(fullfile(input,m.files.edges.name),'r','ieee-le'); assert(fid>=0);
A=zeros(R,R,n);
md=java.security.MessageDigest.getInstance('SHA-256');
for s=1:n
    v=fread(fid,ne,'*double'); assert(numel(v)==ne);
    S=zeros(R); S(up)=v; S(lo)=v; A(:,:,s)=S;
    md.update(typecast(typecast(S(:),'uint8'),'int8'));
end
assert(isempty(fread(fid,1,'uint8'))); fclose(fid);
h=sprintf('%02x',typecast(md.digest(),'uint8'));
assert(strcmp(h,m.full_array_sha256), ...
    'V1441 probe refused cohort %s: the rebuilt array''s SHA-256 %s is not the generator''s %s',name,h,m.full_array_sha256);
fid=fopen(fullfile(input,m.files.behav.name),'r','ieee-le'); assert(fid>=0);
B=fread(fid,[n nb],'*double'); fclose(fid);
assert(isequal(size(B),[n nb]));
fprintf('V1441 probe cohort %s: %d x %d x %d, full array SHA-256 %s (equal to the generator''s)\n',name,R,R,n,h);
end

function y=column(B,m,names)
if ischar(names); names={names}; end
idx=cellfun(@(s) find(strcmp(m.behaviour,s)),names);
assert(numel(idx)==numel(names));
y=B(:,idx);
end

function g=buildgroup(A)
n=size(A,3);
subs(1,n)=subject;
for i=1:n
    subs(i)=subject(A(:,:,i,:),i,"synthetic","none");
end
g=group(subs);
end

function d=use(folder,fns)
addpath(folder);
for j=1:numel(fns)
    assert(strcmp(which(fns{j}),fullfile(folder,[fns{j} '.m'])),'%s is not the pinned upstream file',fns{j});
end
d=folder;
end

function s=hexwords(v)
% run_v1392.m's helper.
s=strjoin(cellstr(num2hex(double(v(:)))),' '); if isempty(s); s='-'; end
end

function s=dash(s)
if isempty(s); s='-'; end
end

function h=hextext(s)
if isempty(s); h='-'; else; h=sprintf('%02x',unicode2native(char(s),'UTF-8')); end
end
