<%inherit file="/layouts/main.mako"/>
<%block name="content">
<h1 class="header">Mako Error</h1>
<p>
A mako error has occurred.<br>
If this happened during an update a simple page refresh may be the solution.<br>
Mako errors that happen during updates may be a one-time error if there were significant ui changes.<br>
</p>
<hr>
<details id="mako-error"><summary>Show/Hide Error</summary>
<br>
<div class="align-center">
<pre>
<% filename, lineno, function, line = backtrace.traceback[-1] %>
File ${filename|h}:${lineno|h}, in ${function|h}:
% if line:
${line|h}
% endif
${str(backtrace.error.__class__.__name__)|h}: ${backtrace.error|h}
</pre>
</div>
</details>
</%block>
