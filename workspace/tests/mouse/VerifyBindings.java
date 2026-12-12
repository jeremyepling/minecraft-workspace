public class VerifyBindings {
    public static void main(String[] args) throws Exception {
        // Verify the installed bindings without initializing GLFW or creating a real window.
        Class.forName("org.lwjgl.glfw.GLFW", false, VerifyBindings.class.getClassLoader()).getDeclaredMethods();
    }
}
