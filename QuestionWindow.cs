// Windows desktop accessibility adapter for one confirmed asynchronous Codex question.
// The program accepts no executable, control selectors, window handle or input script.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Runtime.InteropServices;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using E = System.Windows.Automation.AutomationElement;
using CT = System.Windows.Automation.ControlType;

public static class QuestionWindow {
    public sealed class Prompt {
        public string title {get;set;}
        public string[] options {get;set;}
        public string answer {get;set;}
    }
    public sealed class Batch {
        public string title {get;set;}
        public Prompt[] items {get;set;}
    }
    sealed class Form {
        public E window, doc, area, send, edit, radio;
        public SelectionItemPattern selection;
        public ValuePattern text;
        public InvokePattern submit;
    }
    sealed class NoMatch:Exception {public NoMatch(string s):base(s){}}
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    static void Require(bool ok,string code){if(!ok)throw new NoMatch(code);}
    static string Label(string s){return Regex.Replace((s??"").Trim(),@"\s+"," ");}
    static bool LabelIs(E e,params string[] labels){return labels.Contains(Label(e.Current.Name),StringComparer.Ordinal);}
    static bool MatchesQuestion(E[] list,string source){
        // Inline code and emphasis split the rendered title into adjacent text runs.
        // Compare the whole prompt, not a substring and not the ordinary chat input.
        var runs=list.Where(e=>e.Current.ControlType==CT.Text).Select(e=>e.Current.Name).ToList();
        if(runs.Count<2||!new[]{"问题","Question"}.Contains(Label(runs[0])))return false;
        string text=Label(String.Concat(runs.Skip(1)));
        if(text==Label(source))return true;
        var literal=Regex.Replace(source,@"\x60([^\x60\r\n]+)\x60","$1");
        literal=Regex.Replace(literal,@"\*\*([^*\r\n]+)\*\*","$1");
        return text==Label(literal);
    }
    static bool Visible(E e){return !e.Current.IsOffscreen && !e.Current.BoundingRectangle.IsEmpty;}
    static bool Same(E a,E b){return a!=null && b!=null && Automation.Compare(a,b);}
    static E Single(IEnumerable<E> nodes,string code){
        E[] choices=nodes.Take(2).ToArray();Require(choices.Length==1,code);return choices[0];
    }
    static T Pattern<T>(E e,AutomationPattern id) where T:class{
        object result;
        Require(e.TryGetCurrentPattern(id,out result) && result is T,"PATTERN");
        return result as T;
    }
    static E[] Nodes(E e,TreeScope scope,Condition condition){
        return e.FindAll(scope,condition).Cast<E>().Where(Visible).ToArray();
    }
    static E Active(){
        var handle=GetForegroundWindow();
        Require(handle!=IntPtr.Zero,"FOCUS");
        E window=E.FromHandle(handle);
        Require(window!=null && window.Current.IsEnabled && Visible(window),"FOCUS");
        using(var proc=Process.GetProcessById(window.Current.ProcessId)){
            var apps=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"WindowsApps");
            var trusted=@"^"+Regex.Escape(apps)+@"\\OpenAI\.Codex_[^\\]+\\app\\ChatGPT\.exe$";
            Require(proc.SessionId==Process.GetCurrentProcess().SessionId &&
                Regex.IsMatch(proc.MainModule.FileName,trusted,RegexOptions.IgnoreCase),"APP");
        }
        Require((int)handle==window.Current.NativeWindowHandle,"FOCUS");return window;
    }
    static Form Bind(Batch input){
        var q=input.items[0];
        var f=new Form();f.window=Active();
        var docs=Nodes(f.window,TreeScope.Descendants,new PropertyCondition(E.ControlTypeProperty,CT.Document));
        f.doc=Single(docs.Where(x=>LabelIs(x,Label(input.title))),"DOCUMENT");
        // The observed Electron client uses a Group inside the named conversation
        // document, not a top-level Dialog. The question is also present in history.
        // Start at the native form's dedicated Skip control; never the chat composer.
        var skipNames=new OrCondition(new PropertyCondition(E.NameProperty,"跳过"),new PropertyCondition(E.NameProperty,"Skip"));
        var skips=Nodes(f.doc,TreeScope.Descendants,new AndCondition(
            new PropertyCondition(E.ControlTypeProperty,CT.Button),skipNames));
        var candidates=new List<E>();
        foreach(var skip in skips){
            E parent=TreeWalker.ControlViewWalker.GetParent(skip);
            if(parent==null||parent.Current.ControlType!=CT.Group||!Visible(parent))continue;
            var list=Nodes(parent,TreeScope.Children,Condition.TrueCondition);
            if(list.Length>32||!list.Any(x=>x.Current.ControlType==CT.Text && LabelIs(x,"问题","Question")))continue;
            if(!list.Any(x=>x.Current.ControlType==CT.Button && LabelIs(x,"忽略","Dismiss","Ignore")))continue;
            if(!MatchesQuestion(list,q.title))continue;
            candidates.Add(parent);
        }
        f.area=Single(candidates,"FORM");
        var direct=Nodes(f.area,TreeScope.Children,Condition.TrueCondition);
        f.send=Single(direct.Where(x=>x.Current.ControlType==CT.Button && LabelIs(x,"发送","Send","提交","Submit")),"SUBMIT");
        f.submit=Pattern<InvokePattern>(f.send,InvokePattern.Pattern);
        f.edit=Single(direct.Where(x=>x.Current.ControlType==CT.Edit && LabelIs(x,
             "或自行撰写回复","Or write your own response","Or type your own response","Or write your own reply","Your answer","你的回答")),"EDIT");
        Require(!f.edit.Current.IsPassword&&f.edit.Current.IsEnabled,"EDIT");
        f.text=Pattern<ValuePattern>(f.edit,ValuePattern.Pattern);
        var radios=Nodes(f.area,TreeScope.Descendants,new PropertyCondition(E.ControlTypeProperty,CT.RadioButton));
        Require(radios.Length==q.options.Length && q.options.Select(Label).Distinct().Count()==q.options.Length,"OPTIONS");
        for(int i=0;i<radios.Length;i++){
            Require(LabelIs(radios[i],Label(q.options[i])) && radios[i].Current.IsEnabled,"OPTIONS");
            var sel=Pattern<SelectionItemPattern>(radios[i],SelectionItemPattern.Pattern);
            if(q.options[i]==q.answer){f.radio=radios[i];f.selection=sel;}
            else Require(!sel.Current.IsSelected,"CONFLICT");
        }
        string prior=f.text.Current.Value.TrimEnd('\r','\n');
        Require(prior.Length==0 || (f.radio==null && String.Equals(prior,q.answer,StringComparison.Ordinal)),"CONFLICT");
        Require(f.radio!=null||!f.text.Current.IsReadOnly,"EDIT");
        return f;
    }
    static void SameForm(Form a, Form b){
        Require(Same(a.window,b.window)&&Same(a.doc,b.doc)&&Same(a.area,b.area)&&Same(a.send,b.send)
            &&Same(a.edit,b.edit)&&((a.radio==null&&b.radio==null)||Same(a.radio,b.radio)),"CHANGED");
    }
    static bool Ready(Form form,string answer){
        return form.send.Current.IsEnabled && (form.radio==null ?
            form.text.Current.Value.TrimEnd('\r','\n')==answer:form.selection.Current.IsSelected);
    }
    static bool Handshake(string step,string expected){
        Console.WriteLine(step);Console.Out.Flush();
        return String.Equals(Console.ReadLine(),expected,StringComparison.Ordinal);
    }
    [MTAThread]
    public static int Main(){
        Console.OutputEncoding=new UTF8Encoding(false);
        try{
            var raw=Console.ReadLine();
            Require(!String.IsNullOrEmpty(raw)&&raw.Length<65537,"INPUT");
            var input=new JavaScriptSerializer().Deserialize<Batch>(raw);
            Require(input!=null && !String.IsNullOrWhiteSpace(input.title) && input.items!=null &&
                input.items.Length==1,"BATCH");
            var q=input.items[0];
            Require(!String.IsNullOrWhiteSpace(q.title) && !String.IsNullOrWhiteSpace(q.answer) &&
                q.answer.Length<=1000 && q.options!=null && q.options.Length<=12,"INPUT");
            var original=Bind(input);
            if(!Handshake("READY","CONFIRM"))return 2;
            var target=Bind(input);SameForm(original,target);
            Require(Same(target.window,Active()),"FOCUS");
            if(target.radio!=null){
                if(!target.selection.Current.IsSelected){
                    object invoke;
                    if(target.radio.TryGetCurrentPattern(InvokePattern.Pattern,out invoke))
                        ((InvokePattern)invoke).Invoke();
                    else target.selection.Select();
                }
            }else if(target.text.Current.Value.TrimEnd('\r','\n')!=q.answer)
                target.text.SetValue(q.answer);
            var clock=Stopwatch.StartNew();
            while(!Ready(target,q.answer)&&clock.ElapsedMilliseconds<1500)Thread.Sleep(60);
            Require(Ready(target,q.answer),"VALUE");
            if(!Handshake("ARMED","SUBMIT"))return 3;
            var last=Bind(input);SameForm(target,last);
            Require(Ready(last,q.answer)&&Same(last.window,Active()),"CHANGED");
            last.submit.Invoke();
            Console.WriteLine("INVOKED");return 0;
        }catch(NoMatch e){Console.WriteLine("NO_"+e.Message);return 1;}
        catch(Exception){Console.WriteLine("NO_MATCH");return 1;}
    }
}
