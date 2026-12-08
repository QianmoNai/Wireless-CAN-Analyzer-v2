package dev.qianmo.canview;
public final class WebConfirmTest {
    private static void check(boolean value) { if(!value)throw new AssertionError(); }
    public static void main(String[] args) {
        String expected="https://app.local/index.html";
        check(WebConfirm.allowed(expected,expected,expected,true));
        for(String url:new String[]{null,"https://wrong.local/"}) {
            check(!WebConfirm.allowed(expected,url,expected,true));
            check(!WebConfirm.allowed(expected,expected,url,true));
        }
        check(!WebConfirm.allowed(expected,expected,expected,false));
        WebConfirm<Object> state=new WebConfirm<>();Object first=new Object(),next=new Object();
        check(!state.take(null));state.begin(first);
        check(state.take(state.pending())); // Background or panel switch cancels.
        check(!state.take(first)); // Dismiss callback cannot settle twice.
        state.begin(next);check(!state.take(first));check(state.take(next));
        check(state.pending()==null);
        System.out.println("WebConfirmTest passed");
    }
}
