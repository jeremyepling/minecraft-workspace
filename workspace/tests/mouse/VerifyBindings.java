public class VerifyBindings extends ClassLoader {
    public static void main(String[] args) throws Exception {
        // Verify the installed bindings without initializing GLFW or creating a real window.
        if (args.length == 1 && args[0].equals("sdl")) {
            for (String type : new String[]{"SDLVideo", "SDLMouse"}) {
                Class.forName("org.lwjgl.sdl." + type, false, VerifyBindings.class.getClassLoader()).getDeclaredMethods();
            }
            return;
        }
        var glfw = Class.forName("org.lwjgl.glfw.GLFW", false, VerifyBindings.class.getClassLoader());
        glfw.getDeclaredMethods();
        // Some game loaders let the VM infer the name from the class file.
        try (var stream = glfw.getResourceAsStream("GLFW.class")) {
            var bytes = stream.readAllBytes();
            var inferred = new VerifyBindings().defineClass(null, bytes, 0, bytes.length);
            inferred.getDeclaredMethods();
            if (args.length == 1 && args[0].equals("stub")) {
                inferred.getMethod("main", String[].class).invoke(null, (Object) new String[]{"hidden"});
            }
        }
    }
}
